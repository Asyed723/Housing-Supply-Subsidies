#Houston Statistical Tests: Hot Spots of Need and What Goes With Cost Burden

#Run from the project folder: python analysis/housing_statistical_tests.py
#Needs data/houston_tract_data_2024.gpkg and analysis/subsidized_projects.csv
#Needs the internet for council district and neighborhood names
#Extra libraries: pip install matplotlib statsmodels esda libpysal spreg

#Libraries
import warnings
import requests
import numpy as np
import pandas as pd
import geopandas as gpd
import statsmodels.api as sm
import matplotlib.pyplot as plt
import matplotlib.patheffects as effects
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from pathlib import Path
from scipy import stats
from libpysal.weights import Queen, KNN
from libpysal.weights.util import attach_islands
from esda import Moran, G_Local, fdr
from spreg import GM_Error_Het

#Config
tract_file=Path('data/houston_tract_data_2024.gpkg')
project_file=Path('analysis/subsidized_projects.csv')
output_folder=Path('analysis')
city_map_url='https://services.arcgis.com/NummVBqZSIJKUeVR/ArcGIS/rest/services'

#Texas map projection in meters, and plain latitude and longitude
map_crs='EPSG:32139'
gps_crs='EPSG:4326'

#Rates from very few renters are mostly survey noise, so leave those tracts out
minimum_renters=100

#Tax credit awards after 2021 were mostly not built in time for the 2020-2024 survey
last_award_year=2021

#The usual line for a real pattern: random data would look this strong under 5% of the time
cutoff=0.05
shuffles=9999
simulations=1000
seed=1

#Houston has pieces that do not touch, so this warning is expected
warnings.filterwarnings('ignore', message='The weights matrix is not fully connected')

#Chart Style
rust='#B2430A'
orange='#F2B27A'
blue='#1F4E79'
dark_gray='#4A545E'
light_gray='#E3E6E9'

plt.rcParams.update({
    'font.size': 11,
    'axes.titlesize': 11,
    'axes.titlelocation': 'left',
    'axes.spines.top': False,
    'axes.spines.right': False,
    'xtick.labelsize': 9,
    'ytick.labelsize': 10,
    'legend.fontsize': 10,
    'legend.frameon': False,
    'savefig.dpi': 300,
    'savefig.bbox': 'tight'
})

for file in [tract_file, project_file]:
    if not file.exists():
        raise SystemExit(f'Missing file: {file}. Run this from the project folder.')

#Load Tracts

tracts=gpd.read_file(tract_file).to_crs(map_crs)
tracts=tracts[tracts['In_Houston']].sort_values('GEOID').reset_index(drop=True)

#Severely burdened renters pay half or more of their income in rent
tracts['Severe']=tracts['Renters_50_Percent_Plus']
tracts['Severe_MOE']=tracts['Renters_50_Percent_Plus_MOE']
tracts['Renters_Counted']=tracts['Renters_Total']-tracts['Renters_Not_Computed']
tracts['New_Homes']=tracts['Units_Built_2010_2019']+tracts['Units_Built_2020_Or_Later']
tracts['New_Homes_Percent']=tracts['New_Homes']/tracts['Housing_Units_Total']*100

#Tax credit homes for every 100 renter households
projects=pd.read_csv(project_file, dtype={'GEOID': str})
credits=projects[projects['Program'].str.startswith('Tax credit')]
credits=credits[credits['Year']<=last_award_year]
credit_homes=credits.groupby('GEOID')['Restricted'].sum()
tracts['Tax_Credit_Homes']=tracts['GEOID'].map(credit_homes).fillna(0)
tracts['Tax_Credit_Homes_Per_100']=(
    tracts['Tax_Credit_Homes']/tracts['Renters_Total'].replace(0, np.nan)*100
)

#Council District and Neighborhood Names

#Download the first layer of one of the city's online maps
def get_city_layer(name):
    url=f'{city_map_url}/{name}/FeatureServer'
    response=requests.get(url, params={'f': 'json'}, timeout=120)
    response.raise_for_status()
    layer=response.json()['layers'][0]['id']

    params={'where': '1=1', 'outFields': '*', 'f': 'geojson', 'outSR': 4326}
    response=requests.get(f'{url}/{layer}/query', params=params, timeout=120)
    response.raise_for_status()
    return gpd.read_file(response.text)

#Name each tract after the area that holds its middle point
def get_area_names(layer_name, column):
    areas=get_city_layer(layer_name).to_crs(map_crs)
    areas=areas[areas[column]!='CITY OF HOUSTON']
    points=tracts[['GEOID']].set_geometry(tracts.representative_point())
    named=gpd.sjoin(points, areas[[column,'geometry']], predicate='within')
    named=named.drop_duplicates('GEOID').set_index('GEOID')[column]
    return tracts['GEOID'].map(named)

print('Downloading district and neighborhood names...')
tracts['Council_District']=get_area_names('New_Council_District_Boundaries_2024', 'DISTRICT')
tracts['Neighborhood']=get_area_names('COH_SUPER_NEIGHBORHOODS', 'SNBNAME').str.title()

rate_tracts=tracts[tracts['Renters_Counted']>=minimum_renters].reset_index(drop=True)
print(f'Tracts: {len(tracts)}, with at least {minimum_renters} renters: {len(rate_tracts)}')

#Part 1: Hot Spots

#Tracts are neighbors when they touch, a tract that touches none gets its nearest one
def get_neighbors(df):
    neighbors=Queen.from_dataframe(df, use_index=False, silence_warnings=True)
    if neighbors.islands:
        nearest=KNN.from_dataframe(df, k=1, silence_warnings=True)
        neighbors=attach_islands(neighbors, nearest, silence_warnings=True)
    return neighbors

#Moran's I: do similar tracts sit near each other across the whole city?
#0 means a random pattern, 1 means perfect clustering
def test_clustering(values, neighbors, name):
    neighbors.transform='r'
    np.random.seed(seed)
    result=Moran(values, neighbors, permutations=shuffles)
    print(f"{name}: Moran's I {result.I:.2f}, p-value {result.p_sim:.4f}")
    return {'Measure': name, 'Morans_I': result.I, 'P_Value': result.p_sim}

#Gi*: is a tract together with its neighbors above the city average?
def get_gi_scores(values, neighbors):
    values=np.asarray(values, dtype=float)
    return G_Local(values, neighbors, transform='B', star=True, permutations=0).Zs

#Testing hundreds of tracts turns up false alarms
#Strong hot spots hold after correcting for that, possible ones do not
def group_scores(scores):
    p_values=2*stats.norm.sf(abs(scores))
    strict_cutoff=fdr(p_values, cutoff)
    return np.select(
        [(scores>0) & (p_values<=strict_cutoff), (scores>0) & (p_values<cutoff)],
        ['Strong hot spot','Possible hot spot'],
        default='Not a hot spot'
    )

#How often a tract stays a hot spot when survey error is added again
def test_survey_error(values, errors, neighbors, highest):
    random=np.random.default_rng(seed)
    times_hot=np.zeros(len(values))
    for _ in range(simulations):
        changed=np.clip(values+random.normal(0, errors), 0, highest)
        times_hot+=get_gi_scores(changed, neighbors)>1.96
    return times_hot/simulations*100

#Survey error of the severe burden rate (Census Bureau formula for proportions)
def get_rate_error(df):
    share=df['Severe']/df['Renters_Counted']
    top=df['Severe_MOE']**2
    bottom=df['Renters_Total_MOE']**2+df['Renters_Not_Computed_MOE']**2
    inside=top-share**2*bottom
    inside=inside.where(inside>=0, top+share**2*bottom)
    return np.sqrt(inside)/df['Renters_Counted']/1.645*100

print('\nTesting whether need clusters...')
count_neighbors=get_neighbors(tracts)
rate_neighbors=get_neighbors(rate_tracts)
severe_rate=rate_tracts['Severe']/rate_tracts['Renters_Counted']*100

clustering=pd.DataFrame([
    test_clustering(tracts['Severe'], count_neighbors, 'Number of severely burdened renters'),
    test_clustering(severe_rate, rate_neighbors, 'Percent of renters severely burdened')
])

print('\nFinding hot spots...')
tracts['Count_Score']=get_gi_scores(tracts['Severe'], count_neighbors)
tracts['Count_Hot_Spot']=group_scores(tracts['Count_Score'])
tracts['Count_Stays_Hot_Percent']=test_survey_error(
    tracts['Severe'], tracts['Severe_MOE']/1.645, count_neighbors, np.inf)

rate_tracts['Rate_Score']=get_gi_scores(severe_rate, rate_neighbors)
rate_tracts['Rate_Hot_Spot']=group_scores(rate_tracts['Rate_Score'])
rate_error=get_rate_error(rate_tracts)
rate_tracts['Rate_Stays_Hot_Percent']=test_survey_error(
    severe_rate, rate_error, rate_neighbors, 100)

rate_columns=['Rate_Score','Rate_Hot_Spot','Rate_Stays_Hot_Percent']
tracts=tracts.merge(rate_tracts[['GEOID']+rate_columns], on='GEOID', how='left')
tracts['Rate_Hot_Spot']=tracts['Rate_Hot_Spot'].fillna('Too few renters')

noise=(rate_error**2).mean()/severe_rate.var()
print(f'Share of tract differences in the rate that is survey noise: {noise:.0%}')

#Share of the city found in a group of tracts
def describe_group(name, group):
    return {
        'Group': name,
        'Tracts': len(group),
        'Severely_Burdened_Renters': group['Severe'].sum(),
        'Percent_Of_City_Severely_Burdened': group['Severe'].sum()/tracts['Severe'].sum()*100,
        'Severe_Burden_Percent': group['Severe'].sum()/group['Renters_Counted'].sum()*100,
        'New_Homes_Percent': group['New_Homes'].sum()/group['Housing_Units_Total'].sum()*100,
        'Median_Stays_Hot_Percent': np.nan
    }

hot_groups=['Strong hot spot','Possible hot spot']
summary=[describe_group('All Houston tracts', tracts)]
for measure in ['Rate','Count']:
    for group in hot_groups:
        chosen=tracts[tracts[f'{measure}_Hot_Spot']==group]
        row=describe_group(f'{measure}: {group}', chosen)
        row['Median_Stays_Hot_Percent']=chosen[f'{measure}_Stays_Hot_Percent'].median()
        summary.append(row)

is_hot=tracts['Rate_Hot_Spot'].isin(hot_groups) | tracts['Count_Hot_Spot'].isin(hot_groups)
summary.append(describe_group('Any hot spot', tracts[is_hot]))
summary.append(describe_group('Outside every hot spot', tracts[~is_hot]))
summary=pd.DataFrame(summary).round(1)
print(summary.to_string(index=False))

#Do high need and little new building overlap more than chance would give?
#Same definitions as housing_subsidy_analysis.py
renter_tracts=tracts[tracts['Renters_Total']>0]
high_need=renter_tracts['Severe']>=renter_tracts['Severe'].quantile(2/3)
new_share=renter_tracts['New_Homes_Percent']
little_building=new_share<new_share.median()
overlap=(high_need & little_building).sum()
expected=high_need.sum()*little_building.sum()/len(renter_tracts)
overlap_p=stats.chi2_contingency(pd.crosstab(high_need, little_building), correction=False)[1]
print(f'\nHigh need and little new building: {overlap} tracts, '
      f'{expected:.0f} expected by chance (p-value {overlap_p:.2f})')

tract_columns=['GEOID','NAMELSAD','Council_District','Neighborhood','Renters_Counted',
               'Severe','Severe_MOE','Renters_Severe_Burden_Percent','New_Homes_Percent',
               'Rate_Hot_Spot','Rate_Score','Rate_Stays_Hot_Percent',
               'Count_Hot_Spot','Count_Score','Count_Stays_Hot_Percent']
tracts.loc[is_hot, tract_columns].sort_values(
    ['Council_District','Neighborhood']).round(2).to_csv(
    output_folder/'hot_spot_tracts.csv', index=False)
summary.to_csv(output_folder/'hot_spot_summary.csv', index=False)
clustering.round(4).to_csv(output_folder/'clustering_tests.csv', index=False)

#Part 2: Regression

#The log makes a 10% income difference count the same in poor and rich tracts
print('\nRunning the regressions...')
rate_tracts['Log_Renter_Income']=np.log(rate_tracts['Median_Renter_Income'])
rate_tracts['Log_Rent']=np.log(rate_tracts['Median_Gross_Rent'])

outcomes={'30% or more of income': 'Renters_Burden_Percent',
          '50% or more of income': 'Renters_Severe_Burden_Percent'}

housing=['New_Homes_Percent','Tax_Credit_Homes_Per_100']
comparisons={
    'All tracts, no adjustment': housing,
    'Tracts with similar renter income': housing+['Log_Renter_Income'],
    'Similar income, rent and vacancy': housing+['Log_Renter_Income','Log_Rent',
                                                 'Vacancy_Rate_Percent']
}
full_columns=comparisons['Similar income, rent and vacancy']

#Every comparison uses the same tracts, the ones with all the numbers
model_tracts=rate_tracts.dropna(subset=full_columns).reset_index(drop=True)
model_neighbors=get_neighbors(model_tracts)
model_neighbors.transform='r'
print(f'Tracts in the regressions: {len(model_tracts)}')

#Each result is for 10 more: 10 points more new homes, or 10 more tax credit homes per 100 renters
def save_result(comparison, outcome, column, effect, low, high, p_value, fit):
    return {'Comparison': comparison, 'Rent_Burden': outcome, 'Housing': column,
            'Change_For_10_More': effect*10, 'Low_95': low*10, 'High_95': high*10,
            'P_Value': p_value, 'R_Squared': fit, 'Tracts': len(model_tracts)}

results=[]
for outcome, outcome_column in outcomes.items():
    for comparison, columns in comparisons.items():
        #HC3 errors stay correct when some tracts are noisier than others
        model=sm.OLS(model_tracts[outcome_column],
                     sm.add_constant(model_tracts[columns])).fit(cov_type='HC3')
        ranges=model.conf_int()
        for column in housing:
            results.append(save_result(
                comparison, outcome, column, model.params[column],
                ranges.loc[column,0], ranges.loc[column,1],
                model.pvalues[column], model.rsquared))

    #Check for patterns between neighbors that the model missed
    leftover=Moran(model.resid, model_neighbors, permutations=0)
    print(f"{outcome}: leftover clustering {leftover.I:.3f} (p-value {leftover.p_norm:.2f})")

    #Same full comparison in a spatial error model
    spatial=GM_Error_Het(model_tracts[outcome_column].values,
                         model_tracts[full_columns].values, w=model_neighbors)
    for place, column in enumerate(housing, start=1):
        effect=spatial.betas[place][0]
        error=spatial.std_err[place]
        results.append(save_result(
            'Full comparison, spatial model', outcome, column, effect,
            effect-1.96*error, effect+1.96*error, spatial.z_stat[place][1], spatial.pr2))

results=pd.DataFrame(results)
results.round(4).to_csv(output_folder/'regression_results.csv', index=False)
print(results.round(3).to_string(index=False))

#Repeat the full comparison in other reasonable ways, a result worth using should not depend on one setup
print('\nRepeating the full comparison in other ways...')
income=rate_tracts['Log_Renter_Income']-rate_tracts['Log_Renter_Income'].mean()
rate_tracts['Income_Squared']=income**2
rate_tracts['Income_Cubed']=income**3
rate_tracts['Log_Household_Income']=np.log(rate_tracts['Median_Household_Income'])

all_credits=projects[projects['Program'].str.startswith('Tax credit')]
all_homes=rate_tracts['GEOID'].map(all_credits.groupby('GEOID')['Restricted'].sum()).fillna(0)
rate_tracts['All_Awards_Per_100']=all_homes/rate_tracts['Renters_Total']*100
highest=rate_tracts['Tax_Credit_Homes_Per_100'].quantile(0.99)
rate_tracts['Capped_Per_100']=rate_tracts['Tax_Credit_Homes_Per_100'].clip(upper=highest)

exempt=projects[projects['Program'].str.startswith('Tax-exempt')]
rate_tracts['Tax_Exempt_Sites']=rate_tracts['GEOID'].map(exempt.groupby('GEOID').size()).fillna(0)

rate_neighbors.transform='r'
rate_tracts['Nearby_New_Homes_Percent']=rate_neighbors.sparse@rate_tracts['New_Homes_Percent']

districts=pd.get_dummies(rate_tracts['Council_District'], prefix='District', drop_first=True, dtype=float)
rate_tracts=pd.concat([rate_tracts,districts], axis=1)

controls=['Log_Renter_Income','Log_Rent','Vacancy_Rate_Percent']
enough=rate_tracts['Renters_Counted']>=300
all_rows=enough | ~enough

#Each check: name, columns, which tracts, and whether bigger tracts count more
checks=[
    ('Bigger tracts count more', full_columns, all_rows, True),
    ('Only tracts with 300 or more renters', full_columns, enough, False),
    ('Compare only within council districts', full_columns+list(districts.columns), all_rows, False),
    ('Curved income effect', full_columns+['Income_Squared','Income_Cubed'], all_rows, False),
    ('Extreme tax credit tracts capped', ['New_Homes_Percent','Capped_Per_100']+controls, all_rows, False),
    ('Tax credit awards through 2026', ['New_Homes_Percent','All_Awards_Per_100']+controls, all_rows, False),
    ('Tax-exempt apartments added', full_columns+['Tax_Exempt_Sites'], all_rows, False),
    ('New homes in neighboring tracts added', full_columns+['Nearby_New_Homes_Percent'], all_rows, False),
    ('Income of all households, not only renters',
     housing+['Log_Household_Income','Log_Rent','Vacancy_Rate_Percent'], all_rows, False)
]

check_results=[]
for outcome, outcome_column in outcomes.items():
    for name, columns, chosen, weighted in checks:
        df=rate_tracts[chosen].dropna(subset=columns)
        weights=df['Renters_Counted'] if weighted else np.ones(len(df))
        model=sm.WLS(df[outcome_column], sm.add_constant(df[columns]), weights=weights).fit(cov_type='HC3')
        shown=list(columns[:2])
        if 'Nearby_New_Homes_Percent' in columns:
            shown.append('Nearby_New_Homes_Percent')
        for column in shown:
            check_results.append({
                'Check': name, 'Rent_Burden': outcome, 'Housing': column,
                'Change_For_10_More': model.params[column]*10,
                'P_Value': model.pvalues[column], 'Tracts': len(df)
            })

check_results=pd.DataFrame(check_results)
check_results.round(4).to_csv(output_folder/'regression_checks.csv', index=False)
print(check_results.round(3).to_string(index=False))

#Charts

print('\nDrawing charts...')

#Map: hot spots by rate and by number
hot_colors={'Strong hot spot': rust, 'Possible hot spot': orange}
area_labels={'Acres Homes': (29.925,-95.475), 'Northeast\nHouston': (29.790,-95.215),
             'Sunnyside and\nSouth Park': (29.618,-95.330), 'Alief': (29.680,-95.665),
             'Greater\nInwood': (29.800,-95.500)}

def add_labels(ax, names):
    outline=[effects.withStroke(linewidth=3, foreground='white')]
    for name in names:
        latitude, longitude=area_labels[name]
        point=gpd.GeoSeries(gpd.points_from_xy([longitude],[latitude]), crs=gps_crs).to_crs(map_crs)
        ax.text(point.x[0], point.y[0], name, fontsize=10, ha='center', va='center',
                path_effects=outline)

fig,axes=plt.subplots(1, 2, figsize=(10,5.8), layout='constrained')
panels=[('Rate_Hot_Spot', 'Where the highest share of renters\nis severely burdened',
         ['Acres Homes','Northeast\nHouston','Sunnyside and\nSouth Park','Alief']),
        ('Count_Hot_Spot', 'Where the most severely burdened\nrenters live',
         ['Greater\nInwood'])]
for ax, (column, title, names) in zip(axes, panels):
    tracts.plot(ax=ax, color=light_gray, edgecolor='white', linewidth=0.2)
    for group, color in hot_colors.items():
        tracts[tracts[column]==group].plot(ax=ax, color=color, edgecolor='white', linewidth=0.2)
    add_labels(ax, names)
    ax.set_title(title)
    ax.set_axis_off()

fig.legend(handles=[
    Patch(facecolor=rust, label='Strong hot spot (holds up after correcting for false alarms)'),
    Patch(facecolor=orange, label='Possible hot spot (some may be chance)'),
    Patch(facecolor=light_gray, label='Not a hot spot')
], loc='outside lower center', ncols=1)
fig.savefig(output_folder/'map_hot_spots.png')
plt.close(fig)

#Regression chart
panel_titles={
    'New_Homes_Percent': 'Where 10 points more of the\nhomes were built since 2010',
    'Tax_Credit_Homes_Per_100': 'Where there are 10 more tax credit\nhomes per 100 renters'
}
styles={'30% or more of income': (blue,'o',0.13), '50% or more of income': (rust,'s',-0.13)}
order=list(comparisons)

fig,axes=plt.subplots(1, 2, figsize=(8.6,3.9), sharey=True, layout='constrained')
for ax, column in zip(axes, housing):
    ax.axvline(0, color=dark_gray, linewidth=0.8)
    for outcome, (color, marker, shift) in styles.items():
        for place, comparison in enumerate(order):
            row=results[(results['Housing']==column) & (results['Rent_Burden']==outcome)
                        & (results['Comparison']==comparison)].iloc[0]
            height=len(order)-1-place+shift
            ax.plot([row['Low_95'],row['High_95']], [height,height], color=color, linewidth=1.8)
            ax.plot(row['Change_For_10_More'], height, marker, color=color, markersize=6)
    ax.set_title(panel_titles[column])
    ax.set_xlim(-4,4)
    ax.set_xticks(range(-4,5,2))
    ax.set_ylim(-0.5,len(order)-0.5)
    ax.grid(axis='x', color=light_gray, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.spines['left'].set_visible(False)
    ax.tick_params(axis='y', length=0)

axes[0].set_yticks(range(len(order)), order[::-1])
fig.supxlabel('Difference in share of renters who are cost burdened (percentage points)', fontsize=10)
fig.legend(handles=[
    Line2D([], [], color=color, marker=marker, linewidth=1.8, label=f'Rent takes {outcome}')
    for outcome, (color, marker, _) in styles.items()
], loc='outside upper center', ncols=2)
fig.savefig(output_folder/'burden_regression.png')
plt.close(fig)

print(f'\nFiles saved in: {output_folder.resolve()}')
