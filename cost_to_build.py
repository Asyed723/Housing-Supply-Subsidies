#Cost to Build a New Houston Apartment Compared With the Rent It Earns

#Run from the project folder: python analysis/cost_to_build.py
#Needs census_api.txt in the project folder and an internet connection
#Extra library: matplotlib
#The household survey records are large, so the download can take a minute

#Libraries
import csv
import io
import requests
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from concurrent.futures import ThreadPoolExecutor
from matplotlib.patches import Patch
from pathlib import Path

#Config
state='48'
houston='35000'
permit_year=2025
#Newest household records available are 2024
record_year=2024

output_folder=Path('analysis/cost_to_build')
output_folder.mkdir(parents=True, exist_ok=True)

#Cost Assumptions
#Construction is usually 50% to 70% of total cost (Brookings), and 65% is used here
construction_share=0.65
#Suburban project with a federal construction loan: The Vic at Sunterra, Katy, October 2026
#The loan can cover up to 87% of cost, so the real cost is this much or more
katy_loan=47000000
katy_homes=279
largest_loan_share=0.87
#Houston garage cost per space (WGI, 2026)
garage_space=27806
#Middle of the city's 1.25 to 2 spaces per apartment, rounded
garage_spaces_per_home=1.5
#Land is usually 10% to 20% of total cost (Brookings), and 15% is used here
land_share=0.15

#Income and Running Costs
#Average asking rent for Class A apartments, Houston area, Q2 2026 (Northmarq)
new_apartment_rent=1629
#Average rents after discounts for all apartments in close-in areas, Q2 2026 (Cushman & Wakefield)
area_rents={'Heights, all ages': 1664, 'River Oaks area, all ages': 1956,
            'Downtown, all ages': 2124}
#Parking, pet and other fees per home each month, an assumption
other_income=100
#Vacancy used by federal lenders for market-rate apartments
vacancy=0.07
#State average for Houston-area income-limited apartments with more than 76 homes, 2024
#Total of $7,215 a year, less $1,079 of property tax
running_cost=7215-1079
#Yearly income a project must earn as a share of its cost (Loan Analytics, 2026)
needed_return=0.065

#Property Tax
#2026 rates per $100 for the county, flood control, port, hospital district,
#county education department, City of Houston, Houston ISD and Houston City College
tax_rates={'Harris County': 0.4175, 'Flood Control': 0.05266, 'Port': 0.00603,
           'Hospital District': 0.19528, 'County Education': 0.004797,
           'City of Houston': 0.51919, 'Houston ISD': 0.8421, 'Houston City College': 0.098802}
tax_rate=sum(tax_rates.values())/100
#Appraised value as a share of cost, an assumption
taxable_share=0.75

#Income Limits
#City 2026 limits at 80% of area median income for 1, 2 and 3 people
limits_80={1: 58250, 2: 66600, 3: 74900}
#Share of 1-bedroom homes, with the rest 2-bedroom, close to the mix in new apartments
one_bedroom_share=0.6

#Read API
with open('census_api.txt', 'r') as file:
    api_key=file.read().strip()

#Chart Style
rust='#B2430A'
blue='#1F4E79'
dark_gray='#4A545E'
gray='#AEB9C4'
plt.rcParams.update({
    'font.size': 11,
    'axes.spines.top': False,
    'axes.spines.right': False,
    'axes.axisbelow': True,
    'legend.frameon': False,
    #Show dollar signs as plain text
    'text.parse_math': False,
    'savefig.dpi': 200,
    'savefig.bbox': 'tight'
})

#Part 1: Construction Value on City Permits

print('Downloading building permits...')
permit_url=f'https://www2.census.gov/econ/bps/Place/South%20Region/so{permit_year}a.txt'
response=requests.get(permit_url, timeout=120)
response.raise_for_status()
for row in csv.reader(io.StringIO(response.text)):
    if len(row)>40 and row[1].strip()==state and row[5].strip()==houston:
        permit_homes=int(row[27])
        permit_value=int(row[28])
construction_cost=permit_value/permit_homes
print(f'{permit_homes:,} apartments, ${construction_cost:,.0f} construction value per home')

#Part 2: Rents in Newly Built Apartments

print('\nDownloading household records...')
#Each record has 80 extra weights that measure survey error
weights=['WGTP']+[f'WGTP{i}' for i in range(1,81)]
area='public use microdata area'

#Only the status code is shown on failure, because a full error can contain the API key
def get_records(variables):
    url=f'https://api.census.gov/data/{record_year}/acs/acs1/pums'
    params={'get': 'SERIALNO,'+variables, 'for': f'{area}:*', 'in': f'state:{state}',
            'key': api_key}
    try:
        response=requests.get(url, params=params, timeout=300)
    except requests.RequestException as error:
        raise SystemExit(f'Census failed: {type(error).__name__}')
    if response.status_code!=200:
        raise SystemExit(f'Census failed: HTTP {response.status_code}')
    data=response.json()
    df=pd.DataFrame(data[1:], columns=data[0])
    #Harris County's survey areas all start with 046
    df=df[df[area].str.zfill(5).str.startswith('046')]
    return df.drop(columns=['state',area]).drop_duplicates('SERIALNO')

jobs=['TEN,RNTP,GRNTP,BLD,YRBLT', ','.join(weights[:41]), ','.join(weights[41:])]
with ThreadPoolExecutor(3) as pool:
    parts=list(pool.map(get_records, jobs))
records=parts[0].merge(parts[1], on='SERIALNO').merge(parts[2], on='SERIALNO')
for col in records.columns:
    if col!='SERIALNO':
        records[col]=pd.to_numeric(records[col], errors='coerce')

#Rented homes in buildings with 5 or more homes, built 2020 or later
new_apartments=records[(records['TEN']==3)&(records['RNTP']>0)
                       &(records['BLD'].between(6,9))&(records['YRBLT']>=2020)]

def median_rent(df, col):
    df=df.sort_values(col)
    medians=[]
    for weight in weights:
        running_total=df[weight].clip(lower=0).cumsum()
        medians.append(df[col][running_total>=running_total.iloc[-1]/2].iloc[0])
    medians=np.array(medians, dtype=float)
    return medians[0], 1.645*np.sqrt(4/80*((medians[1:]-medians[0])**2).sum())

survey_rent, survey_margin=median_rent(new_apartments, 'RNTP')
survey_rent_and_utilities, _=median_rent(new_apartments, 'GRNTP')
utilities=survey_rent_and_utilities-survey_rent
print(f'New apartments in Harris County, {record_year}: ${survey_rent:,.0f} a month, '
      f'give or take ${survey_margin:,.0f}, from {len(new_apartments)} records')

#Part 3: Rent Needed and the Funding Gap

#Yearly property tax on one home
def property_tax(cost):
    return cost*taxable_share*tax_rate

#Monthly rent that covers running costs, property tax and the needed return
def rent_needed(cost, needed_return=needed_return):
    yearly_income=cost*needed_return+running_cost+property_tax(cost)
    return yearly_income/(1-vacancy)/12-other_income

#Money left each year after running costs and property tax
def yearly_profit(rent, tax):
    return (rent+other_income)*12*(1-vacancy)-running_cost-tax

#One-time money needed per home, equal to the cost less what the profit can support
def funding_gap(cost, rent, needed_return=needed_return, tax=None):
    if tax is None:
        tax=property_tax(cost)
    return cost-yearly_profit(rent, tax)/needed_return

typical_cost=round(construction_cost/construction_share, -3)
suburban_cost=round(katy_loan/katy_homes/largest_loan_share, -3)
garage_cost=typical_cost+round(garage_space*garage_spaces_per_home, -3)

buildings=pd.DataFrame([['Suburban, surface parking', suburban_cost],
                        ['Typical city permit', typical_cost],
                        ['Typical plus parking garage', garage_cost]],
                       columns=['Building','Cost_Per_Home'])
buildings['Rent_Needed']=[rent_needed(cost) for cost in buildings['Cost_Per_Home']]
buildings['Gap_At_Class_A_Rent']=[funding_gap(cost, new_apartment_rent)
                                  for cost in buildings['Cost_Per_Home']]
buildings['Gap_At_Downtown_Rent']=[funding_gap(cost, area_rents['Downtown, all ages'])
                                   for cost in buildings['Cost_Per_Home']]
buildings=buildings.round(0)
buildings.to_csv(output_folder/'rent_needed.csv', index=False)
print('\nRent needed and funding gap per home')
print(buildings.to_string(index=False))

#How the answer moves with cost and needed return
records_list=[]
for cost in [suburban_cost, typical_cost, garage_cost, 300000]:
    for needed in [0.06, 0.065, 0.07]:
        records_list.append({'Cost_Per_Home': cost, 'Needed_Return_Percent': needed*100,
                             'Rent_Needed': round(rent_needed(cost, needed)),
                             'Gap_At_Class_A_Rent': round(funding_gap(cost, new_apartment_rent, needed))})
checks=pd.DataFrame(records_list)
checks.to_csv(output_folder/'cost_and_return_checks.csv', index=False)
print('\nChecks')
print(checks.to_string(index=False))

#Range for the typical home: construction at 60% to 70% of cost and a 6% to 7% return
typical_low=funding_gap(construction_cost/0.70, new_apartment_rent, 0.06)
typical_high=funding_gap(construction_cost/0.60, new_apartment_rent, 0.07)
typical_gap=funding_gap(typical_cost, new_apartment_rent)
print(f'\nTypical gap: ${typical_gap:,.0f}, range ${typical_low:,.0f} to ${typical_high:,.0f}')

#Gap at Income-Limited Rents
#A 1-bedroom limit uses the average of 1 and 2 people, and a 2-bedroom uses 3 people
def highest_rent(limit):
    one_bedroom=(limits_80[1]+limits_80[2])/2*limit/80*0.30/12
    two_bedroom=limits_80[3]*limit/80*0.30/12
    average=one_bedroom*one_bedroom_share+two_bedroom*(1-one_bedroom_share)
    #Limits include utilities, so take those out
    return average-utilities

records_list=[['Class A rent today', new_apartment_rent]]
for limit in [80,60,30]:
    records_list.append([f'Highest rent at {limit}% of area median income', highest_rent(limit)])
rent_levels=pd.DataFrame(records_list, columns=['Rent_Level','Monthly_Rent'])
rent_levels['Yearly_Profit']=[yearly_profit(rent, property_tax(typical_cost))
                              for rent in rent_levels['Monthly_Rent']]
rent_levels['Gap']=[funding_gap(typical_cost, rent) for rent in rent_levels['Monthly_Rent']]
rent_levels['Yearly_Profit_No_Property_Tax']=[yearly_profit(rent, 0)
                                              for rent in rent_levels['Monthly_Rent']]
rent_levels['Gap_No_Property_Tax']=[funding_gap(typical_cost, rent, tax=0)
                                    for rent in rent_levels['Monthly_Rent']]
rent_levels=rent_levels.round(0)
rent_levels.to_csv(output_folder/'gap_by_rent_level.csv', index=False)
print('\nTypical home at different rents')
print(rent_levels.to_string(index=False))

#Part 4: What Each Step Takes Off the Gap

#A 10-year city tax abatement of 90%, in today's money
years=np.arange(1,11)
city_tax=typical_cost*taxable_share*tax_rates['City of Houston']/100
abatement=(city_tax*0.90/(1+needed_return)**years).sum()
#Six months less interest at 7.5% on land and design, about a quarter of the cost
faster_review=typical_cost*0.25*0.075*0.5

steps=pd.DataFrame([
    ['No property tax at all, permanently', typical_gap-funding_gap(typical_cost, new_apartment_rent, tax=0), 'Public'],
    ['One fewer garage space per home\n(garage buildings only)',
     funding_gap(garage_cost, new_apartment_rent)
     -funding_gap(garage_cost-garage_space, new_apartment_rent), 'Public'],
    ['Free public land', typical_cost*land_share, 'Public'],
    ['Rents 5% higher', typical_gap-funding_gap(typical_cost, new_apartment_rent*1.05), 'Market'],
    ['Investors accept 6% instead of 6.5%', typical_gap-funding_gap(typical_cost, new_apartment_rent, 0.06), 'Market'],
    ['90% off city property tax for 10 years', abatement, 'Public'],
    ['Approval 6 months faster', faster_review, 'Public']],
    columns=['Step','Gap_Reduction','Type']).sort_values('Gap_Reduction')
steps['Gap_Reduction']=steps['Gap_Reduction'].round(0)
steps.iloc[::-1].assign(Step=lambda df: df['Step'].str.replace('\n',' ')).to_csv(
    output_folder/'steps_to_close_gap.csv', index=False)
print('\nTaken off the gap per home')
print(steps.iloc[::-1].to_string(index=False))

#Charts

def finish_chart(fig, ax, title, subtitle, source, file_name):
    ax.set_title(title, loc='left', fontweight='bold', pad=30)
    ax.text(0, 1.035, subtitle, transform=ax.transAxes, color=dark_gray, fontsize=10)
    fig.text(0.01, -0.02, source, fontsize=8.5, color=dark_gray, va='top')
    fig.savefig(output_folder/file_name)
    plt.close(fig)

#Chart 1: Rent Needed and Rent Earned
rows=[(f"{row['Building']}\n(${row['Cost_Per_Home']/1000:,.0f}k to build)", row['Rent_Needed'], rust)
      for _, row in buildings.iterrows()]
rows.append(('Class A apartments,\nHouston area', new_apartment_rent, blue))
rows+=[(name, rent, gray) for name, rent in area_rents.items()]
positions=[0,1,2,3.6,4.6,5.6,6.6]

fig, ax=plt.subplots(figsize=(9,5.4))
for position, (name, rent, color) in zip(positions, rows):
    ax.barh(position, rent, height=0.68, color=color)
    ax.text(rent+25, position, f'${rent:,.0f}', va='center')
ax.set_yticks(positions, [name for name, rent, color in rows])
ax.invert_yaxis()
ax.set_xlim(0,2700)
ax.set_xticks([])
ax.spines['bottom'].set_visible(False)
ax.legend(handles=[Patch(color=rust, label='Rent needed to get built'),
                   Patch(color=blue, label='Rent earned, newer apartments'),
                   Patch(color=gray, label='Rent earned, all apartments in the area')],
          loc='upper center', bbox_to_anchor=(0.36,0.01), ncols=3, fontsize=9.5,
          columnspacing=1.2, handlelength=1.4)
finish_chart(fig, ax, 'A typical new apartment needs about $425 a month more than it earns',
             'Monthly rent per home, 2026',
             'Sources: Census permits, HUD-backed loan, WGI, state operating costs, Northmarq, Cushman & Wakefield.\n'
             'Rent needed covers running costs, property tax and a 6.5% yearly return on cost.',
             'rent_needed_vs_earned.png')

#Chart 2: What Each Step Takes Off the Gap
fig, ax=plt.subplots(figsize=(9,5))
colors=steps['Type'].map({'Public': rust, 'Market': gray})
ax.barh(steps['Step'], steps['Gap_Reduction']/1000, height=0.66, color=colors)
for position, value in enumerate(steps['Gap_Reduction']):
    ax.text(value/1000+0.8, position, f'${value/1000:,.0f}k', va='center')
ax.axvline(typical_gap/1000, color=blue, linewidth=1.6)
ax.text(typical_gap/1000-1, -0.35, f'Full gap:\n${typical_gap/1000:,.0f}k', color=blue,
        ha='right', va='center', fontweight='bold')
ax.set_xlim(0,typical_gap/1000*1.08)
ax.set_xlabel('Taken off the gap per home (thousands of dollars)')
ax.legend(handles=[Patch(color=rust, label='Public policy'), Patch(color=gray, label='Market change')],
          loc='center', bbox_to_anchor=(0.62,0.42))
finish_chart(fig, ax, 'No single city step closes the gap on a typical new apartment',
             f'Typical new apartment costing ${typical_cost/1000:,.0f}k and renting for ${new_apartment_rent:,}',
             'Estimates from analysis/cost_to_build.py. Steps can’t simply be added together.\n'
             'Ending all property tax needs the county, schools and other taxing bodies, not only the city.',
             'steps_to_close_gap.png')

print(f'\nFiles saved in: {output_folder.resolve()}')
