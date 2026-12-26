#Austin and Houston Housing Supply Comparison

#Run from the project folder: python analysis/austin_houston_comparison.py
#Needs census_api.txt in the project folder and an internet connection
#Extra library: matplotlib

#Libraries
import csv
import io
import requests
import pandas as pd
import matplotlib.pyplot as plt
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

#Config
state='48'
city_codes={'Austin': '05000', 'Houston': '35000'}
permit_years=range(2010,2026)
#The Census Bureau did not publish regular 1-year ACS data for 2020
acs_years=[2015,2016,2017,2018,2019,2021,2022,2023,2024,2025]
#Smallest city kept in the check across large cities
large_city_population=300000

output_folder=Path('analysis')
output_folder.mkdir(parents=True, exist_ok=True)

#Read API
with open('census_api.txt', 'r') as file:
    api_key=file.read().strip()

#Links
permit_url='https://www2.census.gov/econ/bps/Place/South%20Region/so{year}a.txt'
population_url=('https://www2.census.gov/programs-surveys/popest/datasets/'
                '2020-2025/cities/totals/sub-est2025_48.csv')
county_url=('https://www2.census.gov/programs-surveys/popest/datasets/'
            '2020-2025/counties/totals/co-est2025-alldata.csv')

#Consumer Price Index, all urban consumers, yearly average
#Average of the two half-year values at fred.stlouisfed.org/data/CUUS0000SA0
price_index={2015: 237.017, 2016: 240.008, 2017: 245.120, 2018: 251.107,
             2019: 255.658, 2021: 270.970, 2022: 292.655, 2023: 304.702,
             2024: 313.689, 2025: 322.115}

#ACS Variables
#The first group in B25113 is renters who moved in within about the last 2 to 4 years
acs_labels={
    'B25001_001E': 'Homes',
    'B25001_001M': 'Homes_MOE',
    'B01003_001E': 'Population',
    'B25064_001E': 'Rent_All_Renters',
    'B25064_001M': 'Rent_All_Renters_MOE',
    'B25113_002E': 'Rent_Recent_Movers',
    'B25113_002M': 'Rent_Recent_Movers_MOE',
    'B25077_001E': 'Home_Value',
    'B25077_001M': 'Home_Value_MOE',
    'B25070_001E': 'Renters_Total',
    'B25070_007E': 'Renters_30_35_Percent',
    'B25070_008E': 'Renters_35_40_Percent',
    'B25070_009E': 'Renters_40_50_Percent',
    'B25070_010E': 'Renters_50_Percent_Plus',
    'B25070_011E': 'Renters_Not_Computed'
}

#Chart Style
colors={'Austin': '#C2571A', 'Houston': '#1F5F99', 'United States': '#7A7F85'}
plt.rcParams.update({
    'font.size': 11,
    'axes.spines.top': False,
    'axes.spines.right': False,
    'axes.grid': True,
    'axes.grid.axis': 'y',
    'grid.color': '#E3E6E8',
    'axes.axisbelow': True,
    'savefig.dpi': 200,
    'savefig.bbox': 'tight'
})

#API Function
#Only the status code is shown on failure, because a full error can contain the API key
def get_census_data(year, geography):
    url=f'https://api.census.gov/data/{year}/acs/acs1'
    params={'get': ','.join(['NAME']+list(acs_labels)), 'key': api_key}
    params.update(geography)
    try:
        response=requests.get(url, params=params, timeout=90)
    except requests.RequestException as error:
        raise SystemExit(f'ACS {year} failed: {type(error).__name__}')
    if response.status_code!=200:
        raise SystemExit(f'ACS {year} failed: HTTP {response.status_code}')

    data=response.json()
    df=pd.DataFrame(data[1:], columns=data[0]).rename(columns=acs_labels)
    for col in acs_labels.values():
        df[col]=pd.to_numeric(df[col], errors='coerce')
        #Large negative numbers are Census codes for missing values
        df.loc[df[col]<0, col]=float('nan')
    df['year']=year
    return df

#Permit Function
def get_permits(year):
    response=requests.get(permit_url.format(year=year), timeout=120)
    response.raise_for_status()
    records=[]
    for row in csv.reader(io.StringIO(response.text)):
        if len(row)<41 or row[1].strip()!=state:
            continue
        for city, code in city_codes.items():
            if row[5].strip()==code:
                units=[int(row[col].strip() or 0) for col in (18,21,24,27)]
                records.append({'City': city, 'year': year,
                                'Months_Reported': int(row[15]),
                                'Single_Family_Units': units[0],
                                'Multifamily_Units': sum(units[1:]),
                                'Total_Units': sum(units)})
    if len(records)!=2:
        raise ValueError(f'Expected 2 cities in {year}, found {len(records)}')
    return records

#Download
print('Downloading Census data...')
all_places={'for': 'place:*', 'in': 'state:*'}
nation={'for': 'us:1'}

with ThreadPoolExecutor(6) as pool:
    place_jobs=[pool.submit(get_census_data, year, all_places) for year in acs_years]
    nation_jobs=[pool.submit(get_census_data, year, nation) for year in acs_years]
    permit_jobs=[pool.submit(get_permits, year) for year in permit_years]

places=pd.concat([job.result() for job in place_jobs], ignore_index=True)
us=pd.concat([job.result() for job in nation_jobs], ignore_index=True)
permits=pd.DataFrame([record for job in permit_jobs for record in job.result()])
print('Download complete.')

#Austin, Houston and the United States by Year
us['City']='United States'
texas=places[places['state']==state].copy()
texas['City']=texas['place'].map({code: city for city, code in city_codes.items()})
trend=pd.concat([texas.dropna(subset=['City']), us], ignore_index=True)

burdened=trend[['Renters_30_35_Percent','Renters_35_40_Percent',
                'Renters_40_50_Percent','Renters_50_Percent_Plus']].sum(axis=1)
trend['Cost_Burdened_Percent']=(
    burdened/(trend['Renters_Total']-trend['Renters_Not_Computed'])*100
).round(1)

#Adjust Rents and Home Values to 2025 Dollars
to_2025=price_index[2025]/trend['year'].map(price_index)
for col in ['Rent_All_Renters','Rent_Recent_Movers','Rent_Recent_Movers_MOE','Home_Value']:
    trend[f'{col}_2025_Dollars']=(trend[col]*to_2025).round(0)

trend=trend.sort_values(['City','year'])
columns=['City','year','Homes','Homes_MOE','Population','Rent_All_Renters',
         'Rent_All_Renters_MOE','Rent_Recent_Movers','Rent_Recent_Movers_MOE','Home_Value',
         'Home_Value_MOE','Cost_Burdened_Percent','Rent_All_Renters_2025_Dollars',
         'Rent_Recent_Movers_2025_Dollars','Rent_Recent_Movers_MOE_2025_Dollars',
         'Home_Value_2025_Dollars']
trend[columns].to_csv(output_folder/'austin_houston_trend.csv', index=False)

#Permits per 1,000 Residents
#2015 to 2025 use ACS population, and earlier years and 2020 use the nearest ACS year
def residents(row):
    city=trend[trend['City']==row['City']].set_index('year')['Population']
    nearest=min(city.index, key=lambda year: abs(year-row['year']))
    return city[nearest]

permits=permits[permits['year']>=2015].copy()
permits['Residents']=permits.apply(residents, axis=1)
permits['Homes_Approved_Per_1000']=(permits['Total_Units']/permits['Residents']*1000).round(1)
permits.to_csv(output_folder/'austin_houston_permits.csv', index=False)

#Population and Migration
population=pd.read_csv(population_url, encoding='latin-1')
population=population[(population['SUMLEV']==162)
                      &(population['PLACE'].isin([int(code) for code in city_codes.values()]))]
counties=pd.read_csv(county_url, encoding='latin-1')
counties=counties[(counties['STATE']==48)&(counties['COUNTY'].isin([201,453]))]

records=[]
for year in range(2021,2026):
    record={'year': year}
    for _, row in population.iterrows():
        record[f"{row['NAME'].replace(' city','')}_Population"]=row[f'POPESTIMATE{year}']
    for _, row in counties.iterrows():
        name=row['CTYNAME'].replace(' County','')
        record[f'{name}_County_Domestic_Migration']=row[f'DOMESTICMIG{year}']
        record[f'{name}_County_International_Migration']=row[f'INTERNATIONALMIG{year}']
    records.append(record)
people=pd.DataFrame(records)
people.to_csv(output_folder/'austin_houston_population.csv', index=False)

#Check Across Large Cities
#Do cities that added more homes have slower rent growth for recent movers?
wide=places.pivot_table(index=['state','place'], columns='year',
                        values=['Homes','Rent_Recent_Movers','Population'])
names=places[places['year']==2025].set_index(['state','place'])['NAME']
cities=pd.DataFrame({
    'City': names,
    'Population_2025': wide[('Population',2025)],
    'Homes_Growth_2021_2025': (wide[('Homes',2025)]/wide[('Homes',2021)]-1)*100,
    'Rent_Growth_2021_2025': (wide[('Rent_Recent_Movers',2025)]
                              /wide[('Rent_Recent_Movers',2021)]-1)*100,
    'Rent_Growth_2023_2025': (wide[('Rent_Recent_Movers',2025)]
                              /wide[('Rent_Recent_Movers',2023)]-1)*100
}).dropna()
cities=cities[cities['Population_2025']>=large_city_population].round(1)
cities.sort_values('Homes_Growth_2021_2025', ascending=False).to_csv(
    output_folder/'large_city_check.csv', index=False)

#Chart 1: Homes Approved per 1,000 Residents
fig, ax=plt.subplots(figsize=(9,5))
for city in city_codes:
    line=permits[permits['City']==city]
    ax.plot(line['year'], line['Homes_Approved_Per_1000'], color=colors[city], linewidth=2.4,
            marker='o', markersize=5)
    last=line.iloc[-1]
    ax.annotate(f"{city}: {last['Homes_Approved_Per_1000']:.1f}",
                (last['year'], last['Homes_Approved_Per_1000']),
                xytext=(9,0), textcoords='offset points', va='center', fontweight='bold')
ax.axvspan(2023.4, 2024.4, color='#EFEFEF', zorder=0)
ax.text(2023.9, 21.5, 'Late 2023 to mid-2024:\nAustin ends parking minimums\nand allows smaller lots', ha='center',
        va='top', fontsize=9.5, color='#444444')
ax.set_ylim(0,22)
ax.set_yticks([0,5,10,15,20])
ax.set_xlim(2014.7,2026.9)
ax.set_xticks(range(2015,2026,2))
ax.set_title("Austin's building peaked before its biggest rule changes", loc='left',
             fontweight='bold', pad=26)
ax.text(0, 1.03, 'Homes approved per 1,000 residents, inside city limits',
        transform=ax.transAxes, color='#444444')
fig.text(0.125, 0.01, 'Source: Census Building Permits Survey and American Community Survey. '
         'Permits are approvals, not finished homes.', fontsize=8.5, color='#555555')
fig.savefig(output_folder/'austin_houston_permits.png')
plt.close(fig)

#Chart 2: Rents Paid by Recent Movers
fig, ax=plt.subplots(figsize=(9,5))
for city in ['Austin','Houston','United States']:
    line=trend[trend['City']==city]
    rent=line['Rent_Recent_Movers_2025_Dollars']
    margin=line['Rent_Recent_Movers_MOE_2025_Dollars']
    ax.plot(line['year'], rent, color=colors[city], linewidth=2.4, marker='o', markersize=5)
    ax.fill_between(line['year'], rent-margin, rent+margin, color=colors[city],
                    alpha=0.15, linewidth=0)
    ax.annotate(f'{city}: ${rent.iloc[-1]:,.0f}', (2025, rent.iloc[-1]), xytext=(9,0),
                textcoords='offset points', va='center', fontweight='bold')
ax.set_ylim(1000,2100)
ax.set_xlim(2014.7,2027.6)
ax.set_xticks(range(2015,2026,2))
ax.yaxis.set_major_formatter(lambda value, position: f'${value:,.0f}')
ax.set_title("Austin's rents are back to 2019 levels after inflation. Houston's are not.",
             loc='left', fontweight='bold', pad=26)
ax.text(0, 1.03, 'Median monthly rent and utilities for recent movers, in 2025 dollars. '
        'Scale starts at $1,000.', transform=ax.transAxes, color='#444444')
fig.text(0.125, 0.01, 'Source: American Community Survey 1-year data, table B25113. '
         'No 2020 data. Shading is the margin of error.', fontsize=8.5, color='#555555')
fig.savefig(output_folder/'austin_houston_rents.png')
plt.close(fig)

#Summary
print('\nHomes approved, 2015 to 2024')
print(permits[permits['year']<=2024].groupby('City')['Total_Units'].sum().to_string())
print('\nTrend')
print(trend[['City','year','Homes','Rent_Recent_Movers','Rent_Recent_Movers_2025_Dollars',
             'Home_Value_2025_Dollars','Cost_Burdened_Percent']].to_string(index=False))
print('\nPopulation and migration')
print(people.T.to_string())
print(f'\nCheck across {len(cities)} large cities (correlation, 0 means no link)')
print(cities[['Homes_Growth_2021_2025','Rent_Growth_2021_2025','Rent_Growth_2023_2025']]
      .corr().round(2).to_string())
print(f'\nFiles saved in: {output_folder.resolve()}')
