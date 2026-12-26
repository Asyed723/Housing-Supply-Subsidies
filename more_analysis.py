#Houston Presentation Additions

#Needs census_api.txt in the project folder and an internet connection

#Libraries
import csv
import io
import re
import requests
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

#Config
state='48'
houston='35000'
harris_county='201'
houston_metro='26420'

permit_years=range(2015,2026)
rent_years=[2015,2017,2019,2021,2023,2025]
#Newest household records available are 2024
record_years=[2015,2019,2024]

#A household earning $35,000 can afford $875 a month at 30% of income
low_income=35000
low_rent=low_income*0.30/12

output_folder=Path('analysis/presentation_additions')
output_folder.mkdir(parents=True, exist_ok=True)

#Consumer Price Index, all urban consumers, yearly average
#Same numbers as austin_houston_comparison.py
price_index={2015: 237.017, 2017: 245.120, 2019: 255.658, 2021: 270.970,
             2023: 304.702, 2024: 313.689, 2025: 322.115}

#City money per home, from the project's earlier reports and their sources
#Homes with income limits, except the downtown program, whose source lists no limits
program_costs=pd.DataFrame(
    [['Downtown Living Initiative, 2012-2016\n(tax rebate, no income limits listed)', 15000, 'Other'],
     ['San Antonio 2022 bond', 15400, 'Other'],
     ['Houston, with 9% tax credits\n(5 recent projects)', 33000, 'Houston'],
     ['Austin 2018 bond', 40000, 'Other'],
     ['Austin 2022 bond', 111000, 'Other'],
     ['Houston, with 4% tax credits\n(9 Harvey projects)', 112000, 'Houston']],
    columns=['Program','City_Money_Per_Home','Group']
)

#Read API
with open('census_api.txt', 'r') as file:
    api_key=file.read().strip()

#Links
permit_url='https://www2.census.gov/econ/bps'
population_url='https://www2.census.gov/programs-surveys/popest/datasets/2020-2025'

#Chart Style
rust='#B2430A'
orange='#F2B27A'
blue='#1F4E79'
dark_gray='#4A545E'
gray='#AEB9C4'
light_gray='#D9DDE1'

plt.rcParams.update({
    'font.size': 11,
    'axes.spines.top': False,
    'axes.spines.right': False,
    'axes.axisbelow': True,
    'grid.color': '#E3E6E8',
    'legend.frameon': False,
    #Show dollar signs as plain text
    'text.parse_math': False,
    'savefig.dpi': 200,
    'savefig.bbox': 'tight'
})

#API Function
#Only the status code is shown on failure, because a full error can contain the API key
def get_census(year, dataset, variables, geography):
    url=f'https://api.census.gov/data/{year}/acs/{dataset}'
    params={'get': variables, 'in': f'state:{state}', 'key': api_key}
    params.update(geography)
    try:
        response=requests.get(url, params=params, timeout=300)
    except requests.RequestException as error:
        raise SystemExit(f'Census {year} failed: {type(error).__name__}')
    if response.status_code!=200:
        raise SystemExit(f'Census {year} failed: HTTP {response.status_code}')
    data=response.json()
    return pd.DataFrame(data[1:], columns=data[0])

def get_labels(year, table):
    url=f'https://api.census.gov/data/{year}/acs/acs1/groups/{table}.json'
    response=requests.get(url, timeout=60)
    response.raise_for_status()
    variables=response.json()['variables']
    return {name: info['label'] for name, info in variables.items()
            if re.fullmatch(rf'{table}_\d+E', name)}

#Chart Function
def finish_chart(fig, ax, title, subtitle, source, file_name):
    ax.set_title(title, loc='left', fontweight='bold', pad=30)
    ax.text(0, 1.035, subtitle, transform=ax.transAxes, color=dark_gray, fontsize=10)
    fig.text(0.01, -0.02, source, fontsize=8.5, color=dark_gray, va='top')
    fig.savefig(output_folder/file_name)
    plt.close(fig)

#Part 1: Homes Approved in the City and Its Suburbs

print('\nDownloading building permits...')

def read_permit_rows(url):
    response=requests.get(url, timeout=120)
    response.raise_for_status()
    return csv.reader(io.StringIO(response.text))

def get_city_permits(year):
    for row in read_permit_rows(f'{permit_url}/Place/South%20Region/so{year}a.txt'):
        if len(row)>40 and row[1].strip()==state and row[5].strip()==houston:
            return sum(int(row[col] or 0) for col in (18,21,24,27))
    raise SystemExit(f'Houston not found in {year} permits')

def get_metro_permits(year):
    #The Census Bureau moved these files in 2024
    if year<2024:
        url=f'{permit_url}/Metro%20(ending%202023)/ma{year}a.txt'
    else:
        url=f'{permit_url}/CBSA%20(beginning%20Jan%202024)/cbsa{year}a.txt'
    for row in read_permit_rows(url):
        if len(row)>16 and row[2].strip()==houston_metro:
            return sum(int(row[col] or 0) for col in (6,9,12,15))
    raise SystemExit(f'Houston area not found in {year} permits')

with ThreadPoolExecutor(6) as pool:
    city_homes=list(pool.map(get_city_permits, permit_years))
    metro_homes=list(pool.map(get_metro_permits, permit_years))

permits=pd.DataFrame({'year': permit_years, 'City': city_homes, 'Metro': metro_homes})
permits['Suburbs']=permits['Metro']-permits['City']
permits['City_Share_Percent']=(permits['City']/permits['Metro']*100).round(1)
permits.to_csv(output_folder/'city_and_suburb_permits.csv', index=False)

cities=pd.read_csv(f'{population_url}/cities/totals/sub-est2025_48.csv', encoding='latin-1')
city_people=cities[(cities['SUMLEV']==162)&(cities['PLACE']==int(houston))]['POPESTIMATE2025'].iloc[0]
metros=pd.read_csv(f'{population_url}/metro/totals/cbsa-est2025-alldata.csv', encoding='latin-1')
metro_people=metros[(metros['CBSA']==int(houston_metro))
                    &(metros['LSAD']=='Metropolitan Statistical Area')]['POPESTIMATE2025'].iloc[0]

last=permits.iloc[-1]
city_rate=last['City']/city_people*1000
suburb_rate=last['Suburbs']/(metro_people-city_people)*1000
print(permits.to_string(index=False))
print(f'Homes approved per 1,000 residents in 2025: city {city_rate:.1f}, suburbs {suburb_rate:.1f}')

fig, ax=plt.subplots(figsize=(9,5))
for col, color, name, rate in [('Suburbs', gray, 'Rest of the Houston area', suburb_rate),
                               ('City', rust, 'City of Houston', city_rate)]:
    ax.plot(permits['year'], permits[col], color=color, linewidth=2.4, marker='o', markersize=5)
    ax.annotate(f'{name}\n{last[col]:,.0f} homes\n{rate:.1f} per 1,000 residents',
                (last['year'], last[col]), xytext=(10,0), textcoords='offset points', va='center')
ax.grid(axis='y')
ax.set_ylim(0,65000)
ax.set_xlim(2014.7,2025.3)
ax.set_xticks(range(2015,2026,2))
ax.yaxis.set_major_formatter(lambda value, position: f'{value:,.0f}')
finish_chart(fig, ax, 'The suburbs approve new homes at about twice the city’s rate',
             'Homes approved each year',
             'Source: Census Building Permits Survey and 2025 population estimates. '
             'Permits are approvals, not finished homes.',
             'city_and_suburb_permits.png')

#Part 2: Homes With Low Rents

print('\nCounting homes with low rents...')

#Read the lowest and highest rent in each group of table B25063
def get_rent_groups(year):
    row=get_census(year, 'acs1', 'group(B25063)', {'for': f'place:{houston}'}).iloc[0]
    groups=[]
    for name, label in sorted(get_labels(year, 'B25063').items()):
        label=label.split('!!')[-1].replace(',', '')
        numbers=[int(number) for number in re.findall(r'\$(\d+)', label)]
        if len(numbers)==2:
            low,high=numbers[0],numbers[1]+1
        elif 'Less than' in label:
            low,high=0,numbers[0]
        elif 'or more' in label:
            low,high=numbers[0],float('inf')
        else:
            continue
        groups.append([low, high, float(row[name]), float(row[name[:-1]+'M'])])
    return pd.DataFrame(groups, columns=['Low','High','Homes','MOE'])

#Rents are compared in 2025 dollars, so the cutoff is lower in earlier years
#A group that contains the cutoff is split evenly
def count_low_rent(year, limit):
    groups=get_rent_groups(year)
    cutoff=limit*price_index[year]/price_index[2025]
    part=((cutoff-groups['Low'])/(groups['High']-groups['Low'])).clip(0,1)
    homes=(groups['Homes']*part).sum()
    margin=np.sqrt(((groups['MOE']*part)**2).sum())
    return {'year': year, 'Rent_Limit_2025_Dollars': limit, 'Homes': round(homes),
            'Homes_MOE': round(margin), 'Percent_Of_Rentals': round(homes/groups['Homes'].sum()*100, 1)}

low_rent_homes=pd.DataFrame([count_low_rent(year, limit)
                             for limit in [875,1000,1250] for year in rent_years])
low_rent_homes.to_csv(output_folder/'low_rent_homes.csv', index=False)
print(low_rent_homes.to_string(index=False))

line=low_rent_homes[low_rent_homes['Rent_Limit_2025_Dollars']==1000]
fig, ax=plt.subplots(figsize=(9,5))
ax.bar(line['year'].astype(str), line['Homes']/1000, width=0.6,
       color=[gray]*(len(line)-1)+[rust])
ax.errorbar(line['year'].astype(str), line['Homes']/1000, yerr=line['Homes_MOE']/1000,
            fmt='none', ecolor=dark_gray, capsize=4, linewidth=1.2)
for position, (_, row) in enumerate(line.iterrows()):
    ax.text(position, (row['Homes']+row['Homes_MOE'])/1000+3,
            f"{row['Homes']/1000:.0f}k\n({row['Percent_Of_Rentals']:.0f}% of rentals)",
            ha='center', va='bottom', fontsize=10)
ax.set_ylim(0,165)
ax.set_ylabel('Rented homes (thousands)')
finish_chart(fig, ax, 'Houston has far fewer homes renting for under $1,000 than in 2015',
             'Rented homes in the city costing under $1,000 a month with utilities, in 2025 dollars',
             'Source: American Community Survey 1-year data, table B25063. Bars show the 90% margin of error.\n'
             'Includes homes whose rent rose, not only homes that were torn down.',
             'low_rent_homes.png')

#Part 3: Household Records for Harris County

print('\nDownloading household records...')

#Each record has 80 extra weights that measure survey error
weights=['WGTP']+[f'WGTP{i}' for i in range(1,81)]
area='public use microdata area'

def get_records(job):
    year,variables=job
    df=get_census(year, 'acs1/pums', 'SERIALNO,'+variables, {'for': f'{area}:*'})
    #Harris County's survey areas all start with 046
    df[area]=df[area].str.zfill(5)
    df=df[df[area].str.startswith('046')]
    return df.drop(columns=['state',area]).drop_duplicates('SERIALNO')

def load_year(year):
    building_type='TYPEHUGQ' if year>=2020 else 'TYPE'
    jobs=[(year, f'{building_type},TEN,VACS,RNTP,GRNTP,GRPIP,HINCP,ADJINC'),
          (year, ','.join(weights[:41])),
          (year, ','.join(weights[41:]))]
    with ThreadPoolExecutor(3) as pool:
        parts=list(pool.map(get_records, jobs))
    df=parts[0].merge(parts[1], on='SERIALNO').merge(parts[2], on='SERIALNO')
    for col in df.columns:
        if col!='SERIALNO':
            df[col]=pd.to_numeric(df[col], errors='coerce')
    df=df[df[building_type]==1].copy()

    #Check against the published county total
    published=get_census(year, 'acs1', 'B25001_001E', {'for': f'county:{harris_county}'})
    if int(published['B25001_001E'].iloc[0])!=df['WGTP'].sum():
        raise SystemExit(f'{year} records do not match the published number of homes')

    #Put money in 2024 dollars
    to_2024=price_index[2024]/price_index[year]
    df['Income_Then']=df['HINCP']*df['ADJINC']
    df['Income']=df['Income_Then']*to_2024
    df['Rent']=df['GRNTP']*to_2024
    df['Asking_Rent']=df['RNTP']*to_2024
    return df

with ThreadPoolExecutor(3) as pool:
    records=dict(zip(record_years, pool.map(load_year, record_years)))

#Add up homes with every weight, then turn the spread into a 90% margin
def add_up(df, selected):
    return df.loc[selected, weights].sum().to_numpy(dtype=float)

def margin(estimates):
    return 1.645*np.sqrt(4/80*((estimates[1:]-estimates[0])**2).sum())

#Empty Homes by Rent
rent_groups=[('$875 or less',0,875),('$876 to $1,250',875,1250),('$1,251 to $1,500',1250,1500),
             ('$1,501 to $2,000',1500,2000),('Over $2,000',2000,float('inf'))]

empty=[]
shortage=[]
for year, df in records.items():
    for_rent=df['VACS']==1
    for name, low, high in rent_groups:
        homes=add_up(df, for_rent&(df['Asking_Rent']>low)&(df['Asking_Rent']<=high))
        empty.append({'year': year, 'Asking_Rent': name, 'Empty_Homes': homes[0],
                      'Empty_Homes_MOE': round(margin(homes))})

    #Homes a low-income renter can afford that are empty or already rented to one
    renters=df['TEN'].isin([3,4])
    low_income_renters=renters&(df['Income']<=low_income)
    available=((low_income_renters&(df['Rent']<=low_rent))
               |(for_rent&(df['Asking_Rent']<=low_rent)))
    need=add_up(df, low_income_renters)
    supply=add_up(df, available)
    shortage.append({'year': year, 'Low_Income_Renters': need[0],
                     'Low_Income_Renters_MOE': round(margin(need)),
                     'Affordable_And_Available': supply[0],
                     'Affordable_And_Available_MOE': round(margin(supply)),
                     'Shortage': need[0]-supply[0], 'Shortage_MOE': round(margin(need-supply)),
                     'Homes_Per_100_Renters': round(supply[0]/need[0]*100, 1),
                     'Homes_Per_100_MOE': round(margin(supply/need)*100, 1)})

empty=pd.DataFrame(empty)
shortage=pd.DataFrame(shortage)
empty.to_csv(output_folder/'empty_homes_by_rent.csv', index=False)
shortage.to_csv(output_folder/'low_rent_shortage.csv', index=False)
print(empty.to_string(index=False))
print(shortage.to_string(index=False))

fig, ax=plt.subplots(figsize=(9,5))
names=[name for name, low, high in rent_groups]
for offset, year, color in [(-0.2,2015,gray),(0.2,2024,rust)]:
    bars=empty[empty['year']==year]
    positions=np.arange(len(names))+offset
    ax.bar(positions, bars['Empty_Homes']/1000, width=0.36, color=color, label=str(year))
    ax.errorbar(positions, bars['Empty_Homes']/1000, yerr=bars['Empty_Homes_MOE']/1000,
                fmt='none', ecolor=dark_gray, capsize=3, linewidth=1.1)
    for position, homes, moe in zip(positions, bars['Empty_Homes'], bars['Empty_Homes_MOE']):
        ax.text(position, (homes+moe)/1000+0.8, f'{homes/1000:.0f}k', ha='center', fontsize=10)
ax.set_xticks(range(len(names)), names, fontsize=9.5)
ax.set_xlabel('Monthly asking rent, in 2024 dollars')
ax.set_ylabel('Empty homes for rent (thousands)')
ax.set_ylim(0,54)
ax.legend(loc='upper right')
finish_chart(fig, ax, 'Empty rentals nearly doubled, but not at rents low earners can pay',
             'Harris County. A household earning $35,000 can afford $875 a month.',
             'Source: American Community Survey household records, 2015 and 2024. Bars show the 90% margin of error.\n'
             'Asking rents may leave out utilities, so the lowest group is an optimistic count.',
             'empty_homes_by_rent.png')

#Part 4: Cost Burden by Income, Adjusted for Inflation
income_groups=[('Under $20k',float('-inf'),20000),('$20k to $35k',20000,35000),
               ('$35k to $50k',35000,50000),('$50k to $75k',50000,75000),
               ('$75k or more',75000,float('inf'))]

burden=[]
for year, df in records.items():
    renters=(df['TEN']==3)&(df['GRNTP']>0)&(df['GRPIP']>0)
    for column in ['Income','Income_Then']:
        for name, low, high in income_groups:
            group=renters&(df[column]>=low)&(df[column]<high)
            share=add_up(df, group&(df['GRPIP']>=30))/add_up(df, group)*100
            burden.append({'year': year, 'Income_Group': name,
                           'Adjusted_For_Inflation': column=='Income',
                           'Cost_Burdened_Percent': round(share[0], 1),
                           'Cost_Burdened_MOE': round(margin(share), 1)})
burden=pd.DataFrame(burden)
burden.to_csv(output_folder/'burden_trend_adjusted.csv', index=False)
print(burden.to_string(index=False))

fig, ax=plt.subplots(figsize=(9,5))
names=[name for name, low, high in income_groups]
rows=np.arange(len(names))[::-1]
real=burden[burden['Adjusted_For_Inflation']]
start=real[real['year']==2015]
end=real[real['year']==2024]
unadjusted=burden[(~burden['Adjusted_For_Inflation'])&(burden['year']==2015)]
ax.hlines(rows, start['Cost_Burdened_Percent'], end['Cost_Burdened_Percent'], color=light_gray, linewidth=6)
ax.plot(unadjusted['Cost_Burdened_Percent'], rows, linestyle='', marker='x', markersize=8,
        markeredgewidth=1.8, color=gray, label='2015 without adjusting (overstates the rise)')
ax.errorbar(start['Cost_Burdened_Percent'], rows, xerr=start['Cost_Burdened_MOE'], fmt='o',
            color=blue, markersize=9, capsize=3, label='2015')
ax.errorbar(end['Cost_Burdened_Percent'], rows, xerr=end['Cost_Burdened_MOE'], fmt='o',
            color=rust, markersize=9, capsize=3, label='2024')
for row, first, final in zip(rows, start['Cost_Burdened_Percent'], end['Cost_Burdened_Percent']):
    #Leave out labels where the two years are too close to tell apart
    if final-first>5:
        ax.text(first, row+0.22, f'{first:.0f}%', ha='center')
        ax.text(final, row+0.22, f'{final:.0f}%', ha='center')
ax.set_yticks(rows, names)
ax.set_ylim(-0.6,4.6)
ax.set_xlim(0,102)
ax.grid(axis='x')
ax.set_xlabel('Renters paying 30% or more of income (%)')
ax.legend(loc='upper center', bbox_to_anchor=(0.45,-0.14), ncols=3)
finish_chart(fig, ax, 'Rent pressure has spread to middle-income renters, even after inflation',
             'Harris County renters by household income, in 2024 dollars',
             '\n\nSource: American Community Survey household records, 2015 and 2024. Lines through dots show the 90% margin of error.',
             'burden_trend_adjusted.png')

#Part 5: City Money per Home by Program
program_costs.to_csv(output_folder/'city_money_by_program.csv', index=False)

fig, ax=plt.subplots(figsize=(9,5))
costs=program_costs.iloc[::-1]
colors=costs['Group'].map({'Houston': rust, 'Other': gray})
ax.barh(costs['Program'], costs['City_Money_Per_Home']/1000, color=colors, height=0.6)
for position, cost in enumerate(costs['City_Money_Per_Home']):
    ax.text(cost/1000+1.5, position, f'${cost/1000:.0f}k', va='center')
ax.set_xlim(0,130)
ax.set_xlabel('City money per home (thousands of dollars)')
finish_chart(fig, ax, 'City money per home varies about sevenfold by program',
             'Not like for like: incomes served, other funding and years differ',
             'Sources: City of Houston, Downtown Redevelopment Authority, City of San Antonio, City of Austin. '
             'Not adjusted for inflation.\nHouston’s two current types are in orange. '
             'Federal tax credits and other public money are not shown.',
             'city_money_by_program.png')

#Part 6: Cost Burden by Income as Shares
print('\nRedrawing cost burden by income...')

row=get_census(2025, 'acs1', 'group(B25074)', {'for': f'place:{houston}'}).iloc[0]
shares=[]
for name, label in sorted(get_labels(2025, 'B25074').items()):
    parts=[part.strip(':') for part in label.split('!!')]
    if len(parts)==4:
        shares.append([parts[2], parts[3], float(row[name])])
shares=pd.DataFrame(shares, columns=['Income','Rent_Share','Households'])

def rent_group(label):
    if '50.0 percent or more' in label:
        return 'Half or more'
    if 'Not computed' in label:
        return 'No income or no rent'
    if label.startswith(('30','35','40')):
        return '30% to half'
    return 'Under 30%'

shares['Rent_Group']=shares['Rent_Share'].map(rent_group)
table=shares.pivot_table(index='Income', columns='Rent_Group', values='Households',
                         aggfunc='sum', sort=False)
table.to_csv(output_folder/'burden_by_income_shares.csv')
total=table.sum(axis=1)
percent=table.div(total, axis=0)*100
print(percent.round(1).to_string())

fig, ax=plt.subplots(figsize=(9,5))
short_names=['Under $10k','$10k to $20k','$20k to $35k','$35k to $50k','$50k to $75k',
             '$75k to $100k','$100k or more']
rows=np.arange(len(percent))[::-1]
left=np.zeros(len(percent))
for group, color, text_color in [('Half or more',rust,'white'),('30% to half',orange,'black'),
                                 ('Under 30%',light_gray,'black'),
                                 ('No income or no rent','white','black')]:
    values=percent[group].to_numpy()
    ax.barh(rows, values, left=left, height=0.66, color=color, label=group,
            edgecolor='white' if color!='white' else gray, linewidth=1)
    for y, value, begin in zip(rows, values, left):
        if value>=6:
            ax.text(begin+value/2, y, f'{value:.0f}%', ha='center', va='center',
                    color=text_color, fontsize=10)
    left+=values
for y, households in zip(rows, total):
    ax.text(101.5, y, f'{households/1000:.0f}k', va='center')
ax.text(101.5, len(percent)-0.35, 'Renter\nhouseholds', va='bottom', fontsize=9, color=dark_gray)
ax.set_yticks(rows, short_names)
ax.set_xlim(0,100)
ax.set_xlabel('Share of renters in each income group (%)')
ax.legend(loc='upper center', bbox_to_anchor=(0.45,-0.14), ncols=4, title='Rent as a share of income')
finish_chart(fig, ax, 'Most renters earning under $35,000 pay half or more of their income in rent',
             'City of Houston, 2025, by household income',
             '\n\n\nSource: American Community Survey 1-year data, table B25074.',
             'burden_by_income_shares.png')

print(f'\nFiles saved in: {output_folder.resolve()}')
