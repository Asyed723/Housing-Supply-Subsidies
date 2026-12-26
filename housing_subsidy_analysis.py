#Houston Housing Subsidy Analysis: Need, Subsidized Homes, Costs and Budgets

#Run from the project folder: python analysis/housing_subsidy_analysis.py
#Run houston_geo_shapes.py and houston_tract_data.py first, this script reads their files
#Extra libraries: matplotlib, openpyxl, pypdfium2

#Libraries
import re
import requests
import pypdfium2 as pdfium
import numpy as np
import pandas as pd
import geopandas as gpd
import matplotlib.pyplot as plt
import matplotlib.patheffects as effects
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from pathlib import Path

#Config
city_file='data/geography/houston_city/houston_city.shp'
tract_file='data/houston_tract_data_2024.gpkg'

output_folder=Path('analysis')
download_folder=Path('data/downloads')
audit_folder=download_folder/'tax_exempt_audits'

output_folder.mkdir(parents=True, exist_ok=True)
audit_folder.mkdir(parents=True, exist_ok=True)

#Texas map projection in meters, and plain latitude and longitude
map_crs='EPSG:32139'
gps_crs='EPSG:4326'

#Links
census_url='https://www2.census.gov/programs-surveys/acs/summary_file/2025/table-based-SF/data/1YRData'
tiger_url='https://www2.census.gov/geo/tiger/TIGER2024'
state_url='https://www.tdhca.texas.gov'
city_map_url='https://services.arcgis.com/NummVBqZSIJKUeVR/ArcGIS/rest/services'

#Counties that Houston touches: Harris, Fort Bend and Montgomery
counties=['48201','48157','48339']

#Tract Groups
needs_most='High need, little new building'
tract_groups=[needs_most,
              'High need, more new building',
              'Lower need, little new building',
              'Lower need, more new building']

#Cost Assumptions
median_rent_2br=1566            #ACS 2025 1-year, table B25031
median_rent_2br_moe=43
income_limit_80=74900           #City 2026 limit, 3 people at 80% of area median income
mortgage_rate=0.0675
mortgage_years=40
debt_coverage=1.30              #Lenders want rent income 1.3 times the loan payment
credit_years=10                 #Tax credits are paid once a year for 10 years
budgets=[10e6,25e6,50e6,100e6]

#Chart Style
rust='#B2430A'
orange='#F2B27A'
blue='#1F4E79'
light_blue='#9FB4C7'
dark_gray='#4A545E'
gray='#AEB9C4'
light_gray='#D9DDE1'

plt.rcParams.update({
    'font.size': 11,
    'axes.titlesize': 11,
    'axes.titlelocation': 'left',
    'axes.spines.top': False,
    'axes.spines.right': False,
    'xtick.labelsize': 9,
    'ytick.labelsize': 9,
    'legend.fontsize': 10,
    'legend.frameon': False,
    'savefig.dpi': 300,
    'savefig.bbox': 'tight'
})

#Downloads

#Download a file once, later runs use the saved copy
def download_file(url, file_path):
    if not file_path.exists():
        print(f'Downloading: {url}')
        response=requests.get(url, timeout=300)
        response.raise_for_status()
        file_path.write_bytes(response.content)
    return file_path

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

#Need and New Building by Tract

print('\nGrouping census tracts...')

city=gpd.read_file(city_file).to_crs(map_crs)

city_tracts=gpd.read_file(tract_file).to_crs(map_crs)
city_tracts=city_tracts[city_tracts['In_Houston']].copy()

tracts=city_tracts[city_tracts['Renters_Total']>0].copy()

#Severely burdened renters pay half or more of their income in rent
tracts['Severe']=tracts['Renters_50_Percent_Plus']
tracts['Severe_MOE_Squared']=tracts['Renters_50_Percent_Plus_MOE']**2
tracts['Renters_Counted']=tracts['Renters_Total']-tracts['Renters_Not_Computed']
tracts['New_Homes']=tracts['Units_Built_2010_2019']+tracts['Units_Built_2020_Or_Later']
tracts['New_Homes_Share']=tracts['New_Homes']/tracts['Housing_Units_Total']

#High need: top third of tracts by number of severely burdened renters
#Little new building: below the middle tract's share of homes built since 2010
high_need=tracts['Severe']>=tracts['Severe'].quantile(2/3)
little_building=tracts['New_Homes_Share']<tracts['New_Homes_Share'].median()

tracts['Tract_Group']=np.select(
    [high_need & little_building, high_need, little_building],
    tract_groups[:3],
    default=tract_groups[3]
)

group_table=tracts.groupby('Tract_Group').agg(
    Tracts=('GEOID','size'),
    Severe=('Severe','sum'),
    New_Homes=('New_Homes','sum')
).loc[tract_groups]

group_table['Severe_Percent']=group_table['Severe']/group_table['Severe'].sum()*100
group_table['New_Homes_Percent']=group_table['New_Homes']/group_table['New_Homes'].sum()*100

#Tax Credit Apartments

print('\nReading the state tax credit list...')

credit_file=download_file(
    f'{state_url}/sites/default/files/multifamily/docs/HTCPropertyInventory.xlsx',
    download_folder/'tax_credit_list.xlsx'
)

credit_list=pd.read_excel(credit_file, sheet_name='PropInventory')
credit_list.columns=credit_list.columns.str.strip()

credit_list=credit_list.rename(columns={
    'Development Name': 'Name',
    'Program Type': 'Credit_Type',
    'Total Units': 'Homes',
    'LIHTC Units': 'Restricted',
    'LIHTC Amt Awarded': 'Yearly_Credit'
})

for col in ['Year','Homes','Restricted','Yearly_Credit','Latitude','Longitude']:
    credit_list[col]=pd.to_numeric(credit_list[col], errors='coerce')

#Address Lookup
#Some lists give only a street address, so match it to Census street files

short_words={
    'STREET': 'ST', 'DRIVE': 'DR', 'ROAD': 'RD', 'AVENUE': 'AVE', 'AV': 'AVE',
    'BOULEVARD': 'BLVD', 'LANE': 'LN', 'COURT': 'CT', 'PARKWAY': 'PKWY', 'PKY': 'PKWY',
    'CIRCLE': 'CIR', 'PLACE': 'PL', 'HIGHWAY': 'HWY', 'FREEWAY': 'FWY', 'NORTH': 'N',
    'SOUTH': 'S', 'EAST': 'E', 'WEST': 'W', 'TRAIL': 'TRL', 'CROSSING': 'XING',
    'TRACE': 'TRCE', 'COVE': 'CV', 'STATION': 'STA', 'SQUARE': 'SQ'
}

#Write street names the same way everywhere, such as "Main Street" to "MAIN ST"
def clean_street(name):
    words=re.sub(r'[^A-Z0-9 ]', ' ', str(name).upper()).split()
    return ' '.join(short_words.get(word, word) for word in words)

#Street name without direction or type, such as "N MAIN ST" to "MAIN"
def street_core(name):
    return ' '.join(word for word in name.split() if word not in short_words.values())

def find_zip(text):
    match=re.search(r'7\d{4}', str(text))
    return match[0] if match else None

#Each street piece has one range of house numbers on each side
def get_street_ranges():
    streets=[]
    for county in counties:
        file_name=f'tl_2024_{county}_addrfeat.zip'
        zip_path=download_file(f'{tiger_url}/ADDRFEAT/{file_name}', download_folder/file_name)
        streets.append(gpd.read_file(zip_path))
    streets=pd.concat(streets, ignore_index=True)

    sides=[]
    for side in ['L','R']:
        df=streets[['FULLNAME',f'{side}FROMHN',f'{side}TOHN',f'ZIP{side}','geometry']].copy()
        df.columns=['Street','First','Last','Zip','geometry']
        sides.append(df)
    ranges=pd.concat(sides).sort_index(kind='stable')

    ranges['First']=pd.to_numeric(ranges['First'], errors='coerce')
    ranges['Last']=pd.to_numeric(ranges['Last'], errors='coerce')
    ranges=ranges.dropna(subset=['First','Last'])

    ranges['Street']=ranges['Street'].map(clean_street)
    ranges['Core']=ranges['Street'].map(street_core)
    return ranges.sort_values('Street', kind='stable')

#Returns the point, or nothing when no close match is found
def find_address(address, zip_code):
    match=re.match(r'\s*(\d+)\s*(?:-\s*\d+)?\s+(.+)', str(address).replace('\n', ' ').strip())
    if not match:
        return None

    number=int(match[1])
    street=clean_street(re.split(r',|#|\bSuite\b|\bApt\b|\bUnit\b', match[2])[0])

    found=street_ranges[street_ranges['Street']==street]
    if found.empty:
        found=street_ranges[street_ranges['Core']==street_core(street)]

    #How far the house number is from each range, zero means inside it
    low=found[['First','Last']].min(axis=1)
    high=found[['First','Last']].max(axis=1)
    found=found.assign(
        Gap=np.maximum(np.maximum(low-number, number-high), 0),
        Wrong_Zip=(found['Zip']!=zip_code) if zip_code else False,
        Wrong_Side=found['First']%2!=number%2
    )
    found=found[found['Gap']<=60]
    if found.empty:
        return None

    best=found.sort_values(['Wrong_Zip','Wrong_Side','Gap'], kind='stable').iloc[0]

    #Without the right zip code, the house number has to be an exact fit
    if best['Wrong_Zip'] and best['Gap']>0:
        return None

    position=0.5
    if best['Gap']==0 and best['First']!=best['Last']:
        position=(number-best['First'])/(best['Last']-best['First'])
    return best['geometry'].interpolate(position, normalized=True)

print('\nReading street files...')
street_ranges=get_street_ranges()
street_crs=street_ranges.crs

#Place Apartments on the Map

#Entries within a short distance of each other count as one site
def mark_sites(points, distance):
    areas=gpd.GeoDataFrame(geometry=[points.buffer(distance).union_all()], crs=points.crs)
    areas=areas.explode(ignore_index=True)
    return gpd.sjoin(points[['geometry']], areas, predicate='within')['index_right']

def keep_inside(points, area):
    return gpd.sjoin(points, area[['geometry']], predicate='within').drop(columns='index_right')

def add_tract(points):
    tract_columns=tracts[['GEOID','Tract_Group','geometry']]
    return gpd.sjoin(points, tract_columns, predicate='within').drop(columns='index_right')

#Tax credit apartments that have coordinates
credit_homes=credit_list[credit_list['Restricted']>0]
has_point=credit_homes['Latitude'].notna()

with_point=credit_homes[has_point].copy()
with_point=gpd.GeoDataFrame(
    with_point,
    geometry=gpd.points_from_xy(with_point['Longitude'], with_point['Latitude']),
    crs=gps_crs
).to_crs(map_crs)

#Houston entries that only have an address
in_houston=credit_homes['Project City'].astype(str).str.strip().str.lower()=='houston'
no_point=credit_homes[~has_point & in_houston].copy()
no_point['geometry']=[
    find_address(address, find_zip(zip_code))
    for address, zip_code in zip(no_point['Project Address'], no_point['Zip Code'])
]
no_point=gpd.GeoDataFrame(no_point, geometry='geometry', crs=street_crs)
no_point=no_point[no_point.geometry.notna()].to_crs(map_crs)

credit_sites=keep_inside(pd.concat([with_point,no_point]), city)

#A site can win credits more than once, so keep its newest award
credit_sites['Site']=mark_sites(credit_sites, 100)
credit_sites=credit_sites.sort_values('Year').drop_duplicates('Site', keep='last')
credit_sites['Program']='Tax credit '+credit_sites['Credit_Type'].str[:2]

#Tax-Exempt Apartments

print('\nReading the state tax-exempt lists...')

pfc_file=download_file(f'{state_url}/sites/default/files/pmcdocs/26-PFC-Reported-Devs_0.xlsx',
                       download_folder/'pfc_list.xlsx')
hfc_file=download_file(f'{state_url}/sites/default/files/pmcdocs/26-HFC-Extension-List.xlsx',
                       download_folder/'hfc_list.xlsx')

#Public facility corporations (PFC), newest report for each property
pfc=[]
for year in [2024,2025,2026]:
    df=pd.read_excel(pfc_file, sheet_name=f'{year} Reports Received')
    df.columns=df.columns.astype(str).str.strip()
    pfc.append(df)

pfc=pd.concat(pfc, ignore_index=True).dropna(subset=['Property Name'])
pfc['Clean_Name']=pfc['Property Name'].map(clean_street)
pfc=pfc.drop_duplicates('Clean_Name', keep='last')
pfc=pfc.rename(columns={'Property Name': 'Name', 'Zip Code': 'Zip'})
pfc['Program']='Tax-exempt PFC'

#Housing finance corporations (HFC)
hfc=pd.read_excel(hfc_file, sheet_name='2026 Reports Received')
hfc.columns=hfc.columns.astype(str).str.split().str.join(' ')
hfc=hfc.dropna(subset=['Property'])
hfc=hfc.rename(columns={
    'Property': 'Name',
    'Prop Street Address': 'Address',
    'Prop City & Zip': 'Zip',
    'Property County': 'County'
})
hfc['Program']='Tax-exempt HFC'

list_columns=['Name','Address','Zip','County','Program']
exempt=pd.concat([pfc[list_columns],hfc[list_columns]], ignore_index=True)
exempt=exempt[exempt['County'].astype(str).str.contains('Harris|Fort Bend|Montgomery')]
exempt['Name']=exempt['Name'].astype(str).str.split().str.join(' ')

exempt['geometry']=[
    find_address(address, find_zip(zip_code))
    for address, zip_code in zip(exempt['Address'], exempt['Zip'])
]
exempt_sites=gpd.GeoDataFrame(exempt, geometry='geometry', crs=street_crs)
exempt_sites=exempt_sites[exempt_sites.geometry.notna()].to_crs(map_crs)
print(f'Tax-exempt apartments placed on the map: {len(exempt_sites)} of {len(exempt)}')

exempt_sites['Site']=mark_sites(exempt_sites, 80)
exempt_sites=keep_inside(exempt_sites.drop_duplicates('Site'), city)

#Save one list of subsidized projects
credit_mapped=add_tract(credit_sites)
exempt_mapped=add_tract(exempt_sites)

projects=pd.concat([credit_mapped,exempt_mapped]).to_crs(gps_crs)
projects['Latitude']=projects.geometry.y.round(6)
projects['Longitude']=projects.geometry.x.round(6)
projects[['Name','Program','Year','Homes','Restricted','GEOID',
          'Tract_Group','Latitude','Longitude']].to_csv(
    output_folder/'subsidized_projects.csv', index=False)

#Tax credit homes for every 100 severely burdened renters
group_table['Tax_Credit_Homes']=credit_mapped.groupby('Tract_Group')['Restricted'].sum()
group_table['Homes_Per_100_Severe']=group_table['Tax_Credit_Homes']/group_table['Severe']*100
group_table['Tax_Exempt_Sites']=exempt_mapped.groupby('Tract_Group').size()

print('\nTract groups:')
print(group_table.round(1).to_string())

#Check that the result holds when need and new building are defined other ways
def test_definition(name, need, building, cutoff):
    selected=(need>=need.quantile(cutoff)) & (building<building.median())
    credit_selected=credit_mapped['GEOID'].isin(tracts.loc[selected,'GEOID'])
    inside=credit_mapped.loc[credit_selected,'Restricted'].sum()/tracts.loc[selected,'Severe'].sum()
    outside=credit_mapped.loc[~credit_selected,'Restricted'].sum()/tracts.loc[~selected,'Severe'].sum()
    severe=tracts.loc[selected,'Severe'].sum()/tracts['Severe'].sum()
    new_homes=tracts.loc[selected,'New_Homes'].sum()/tracts['New_Homes'].sum()
    print(f'{name}: {selected.sum()} tracts, {severe:.0%} of severely burdened renters, '
          f'{new_homes:.0%} of new homes, tax credit homes per 100: '
          f'{inside*100:.1f} inside and {outside*100:.1f} outside')

print('\nOther definitions:')
test_definition('Main definition', tracts['Severe'], tracts['New_Homes_Share'], 2/3)
test_definition('Renters per square mile', tracts['Severe']/tracts.area, tracts['New_Homes_Share'], 2/3)
test_definition('Share of renters', (tracts['Severe']/tracts['Renters_Counted']).fillna(0),
                tracts['New_Homes_Share'], 2/3)
test_definition('Top half of tracts', tracts['Severe'], tracts['New_Homes_Share'], 1/2)
test_definition('Number of new homes', tracts['Severe'], tracts['New_Homes'], 2/3)

#Council Districts

print('\nAdding up council districts...')

districts=get_city_layer('New_Council_District_Boundaries_2024').to_crs(map_crs)
districts=districts[districts['DISTRICT']!='CITY OF HOUSTON'].dissolve('DISTRICT')

def add_district(points):
    return gpd.sjoin(points, districts[['geometry']], predicate='within')

#A tract belongs to the district that holds its center
tract_centers=tracts.copy()
tract_centers['geometry']=tracts.representative_point()
tract_centers=add_district(tract_centers)

by_district=tract_centers.groupby('DISTRICT')
district_table=by_district.agg(
    Renters=('Renters_Total','sum'),
    Severely_Burdened_Renters=('Severe','sum'),
    Severely_Burdened_MOE=('Severe_MOE_Squared','sum')
)
district_table['Severely_Burdened_MOE']=np.sqrt(district_table['Severely_Burdened_MOE'])
district_table['Severe_Burden_Percent']=(
    by_district['Severe'].sum()/by_district['Renters_Counted'].sum()*100
)
district_table['Homes_Built_Since_2010_Percent']=(
    by_district['New_Homes'].sum()/by_district['Housing_Units_Total'].sum()*100
)
district_table['High_Need_Little_Building_Tracts']=(
    tract_centers[tract_centers['Tract_Group']==needs_most].groupby('DISTRICT').size()
)
district_table['Tax_Credit_Homes']=(
    add_district(credit_sites).groupby('DISTRICT')['Restricted'].sum()
)
district_table['Tax_Credit_Homes_per_100_Severely_Burdened']=(
    district_table['Tax_Credit_Homes']/district_table['Severely_Burdened_Renters']*100
)
district_table['Tax_Exempt_Sites']=add_district(exempt_sites).groupby('DISTRICT').size()

district_table.index.name='Council_District'
district_table.round(1).to_csv(output_folder/'council_districts.csv')

#Income Limits

#State audit letters for tax-exempt apartments in Harris County
print('\nReading tax-exempt audit letters...')

def find_text(pattern, text):
    match=re.search(pattern, text)
    return ' '.join(match[1].split()) if match else None

#The last whole number on a line is the total number of homes
def last_number(text):
    numbers=re.findall(r'(?<![\d%])\d[\d,]*(?![\d%])', text)
    return int(numbers[-1].replace(',', '')) if numbers else 0

def read_audit(file_path):
    pages=pdfium.PdfDocument(file_path)
    text='\n'.join(page.get_textpage().get_text_range() for page in pages)
    text=text.replace('\r', '')

    #Some letters run table rows together, so start each row on its own line
    text=re.sub(r' (?=\d+% AMI Units|Other AMI Units|Market Units|Total Restricted Units)', '\n', text)

    audit={
        'name': find_text(r'HFC Property Name (.+?) Is the Regulatory', text),
        'addr': find_text(r'HFC Property Street Address (.+?) Regulatory Agreement', text),
        'city': find_text(r'HFC City, State Zip (.+?) Development Type', text),
        'sponsor': find_text(r'HFC Sponsor (.+?)(?: \1)?\n', text),   #Name, then city if different
        'type': find_text(r'Development Type (.+?)(?: Property County|\n)', text),
        'units': find_text(r'Total Number of Units in the Development ([\d,]+)', text),
        'restr': None, 'le60': 0, 'm61_80': 0, 'gt80': 0, 'market': None
    }

    #Add up homes by income limit, as a share of area median income (AMI)
    for line in text.splitlines():
        limit=re.match(r'(\d+)% AMI Units(.*)', line)
        other=re.match(r'Other AMI Units:\s*\[\D*(\d+)\s*%[^\]]*\](.*)', line)
        match=limit or other
        if match:
            percent=int(match[1])
            homes=last_number(match[2])
            if percent<=60:
                audit['le60']+=homes
            elif percent<=80:
                audit['m61_80']+=homes
            else:
                audit['gt80']+=homes
        elif line.startswith('Market Units'):
            audit['market']=last_number(line)
        elif line.startswith('Total Restricted Units') and audit['restr'] is None:
            audit['restr']=last_number(line)
    return audit

audit_page=requests.get(f'{state_url}/housing-finance-corporation-compliance-monitoring', timeout=60)
audit_page.raise_for_status()
audit_links=sorted(set(re.findall(r'href="([^"]*Harris[^"]*\.pdf)"', audit_page.text)))

audits=[]
for link in audit_links:
    file_name=re.sub(r'[^A-Za-z0-9.-]', '_', link.split('/')[-1])
    audits.append(read_audit(download_file(state_url+link, audit_folder/file_name)))

audits=pd.DataFrame(audits).drop_duplicates('name')
audits['units']=pd.to_numeric(audits['units'].str.replace(',', ''))
audits.to_csv(output_folder/'tax_exempt_audits_2026.csv', index=False)

#Use only audits where the income groups add up to the restricted total
audit_total=audits[['le60','m61_80','gt80']].sum(axis=1)
complete=audits[((audits['restr']-audit_total).abs()<=2) & audits['units'].notna()]

exempt_mix=complete[['le60','m61_80','gt80']].sum()
exempt_mix['no_limit']=complete['units'].sum()-exempt_mix.sum()

print(f'Audits read: {len(audits)}, with complete income limits: {len(complete)}')
print(f"Purchases of existing buildings: {(audits['type']=='Acquisition').sum()}")

#New apartments that the city helped pay for, 2015-2025
city_projects=get_city_layer('HCDD_Projects_2015-2025_MF')

tier_columns=['F30_pct','F50_pct','F60_pct','F80pct']
for col in tier_columns+['Total_Unit','LMI_Units']:
    numbers=city_projects[col].astype(str).str.replace(r'[^0-9.]', '', regex=True)
    city_projects[col]=pd.to_numeric(numbers, errors='coerce').fillna(0)

tier_total=city_projects[tier_columns].sum(axis=1)
city_new=city_projects[
    city_projects['Activity'].astype(str).str.contains('New')
    & (city_projects['LMI_Units']>0)
    & ((tier_total-city_projects['LMI_Units']).abs()<=2)
]
print(f'City-funded new projects with complete income limits: {len(city_new)}')

#Homes in each income group, both programs in the same order
income_groups=['30% or less','31% to 50%','51% to 60%','61% to 80%','Above 80%','No limit']

city_homes=[city_new[col].sum() for col in tier_columns]
city_homes+=[0, city_new['Total_Unit'].sum()-city_new['LMI_Units'].sum()]

#No audited home had a limit of 50% or less, so all of le60 is 51% to 60%
exempt_homes=[0, 0, exempt_mix['le60'], exempt_mix['m61_80'],
              exempt_mix['gt80'], exempt_mix['no_limit']]

income_mix=pd.DataFrame({'City': city_homes, 'Exempt': exempt_homes}, index=income_groups)
income_mix=income_mix/income_mix.sum()*100

print('\nPercent of homes by income limit:')
print(income_mix.round(1).to_string())

#Public Cost per Home

print('\nComparing public cost per home...')

#Hurricane Harvey recovery projects, copied from the city's April 2024 dashboard
harvey=pd.read_csv(output_folder/'city_harvey_projects.csv')

#Projects that the state tax credit list spells differently
state_names={
    '2100 Memorial': '2100 Memorial Drive',
    'The Citadel (fka Elgin Place)': 'The Citadel',
    'NHH at Avenue J': 'Avenue J',
    'Magnificant House': 'Magnificat',
    'New Hope Housing Savoy': 'Savoy',
    'Connect South Apartments': 'Connect South',
    'W. Leo Daniels Towers I': 'Leo Daniels',
    'The Gale Winds Apartments': 'Gale Winds',
    'Briarwest Apartments': 'Briarwest',
    'South Rice Apartments': 'South Rice'
}

#Find each project's tax credits, adding up its awards since 2015
harris_credits=credit_list[credit_list['Project County'].astype(str).str.contains('Harris')
                       & (credit_list['Year']>=2015)]

credit_types=[]
yearly_credits=[]
for project in harvey['project']:
    name=state_names.get(project, project)
    awards=harris_credits[harris_credits['Name'].astype(str).str.contains(name, case=False, regex=False)]
    main_awards=awards[awards['Restricted']>0]
    if main_awards.empty:
        credit_types.append(None)
        yearly_credits.append(np.nan)
    else:
        credit_types.append(main_awards['Credit_Type'].iloc[-1])
        yearly_credits.append(awards['Yearly_Credit'].sum())

harvey['Credit_Type']=credit_types
harvey['Tax_Credits']=np.array(yearly_credits)*credit_years
harvey=harvey.dropna(subset=['Tax_Credits'])

#Recent projects, copied from 2025-2026 city and state documents
recent=pd.DataFrame(
    [['New Hope Housing Avenue C', 3.0e6, 10.0e6, 1734273, 120],
     ['New Hope Housing Wheatley', 4.0e6, 0, 2000000, 103],
     ['The Rushmore', 3.0e6, 0, 1725000, 85],
     ['Boulevard 61', 2.5e6, 0, 1725000, 90],
     ['New Faith Senior Village', 4.0e6, 0, 2000000, 98]],
    columns=['project','city_money','county_money','Yearly_Credit','restricted']
)
recent['Tax_Credits']=recent['Yearly_Credit']*credit_years

#Total money divided by total income-restricted homes
harvey_homes=harvey['restricted'].sum()
recent_homes=recent['restricted'].sum()

cost_table=pd.DataFrame({
    'City': [harvey['city_money'].sum()/harvey_homes, recent['city_money'].sum()/recent_homes],
    'County': [0, recent['county_money'].sum()/recent_homes],
    'Tax_Credits': [harvey['Tax_Credits'].sum()/harvey_homes, recent['Tax_Credits'].sum()/recent_homes]
}, index=[f'Harvey recovery\n{len(harvey)} projects', f'Recent rounds\n{len(recent)} projects'])

cost_table['Total']=cost_table.sum(axis=1)
print(cost_table.round(0).to_string())

#What Bigger Budgets Could Add

#Highest monthly rent allowed for a 2-bedroom at each income limit
#Rent is 30% of the income limit for 3 people
rent_caps={}
for limit in [30,50,60,80]:
    rent_caps[limit]=income_limit_80*limit/80*0.30/12

#Rent lost by going from the 60% limit to the 30% limit means a smaller loan
#The city would have to replace that part of the loan
months=mortgage_years*12
monthly_rate=mortgage_rate/12
payment_per_dollar=monthly_rate/(1-(1+monthly_rate)**-months)

rent_lost=rent_caps[60]-rent_caps[30]
extra_for_30=rent_lost/debt_coverage/payment_per_dollar

#New money goes to 4% credit projects, because the state limits 9% credits
four_percent=harvey[harvey['Credit_Type'].str.startswith('4%')]
city_cost=four_percent['city_money'].sum()/four_percent['restricted'].sum()
project_costs=four_percent['city_money']/four_percent['restricted']

budget_table=pd.DataFrame({
    'Budget': budgets,
    'Homes': [budget/city_cost for budget in budgets],
    'Homes_Low': [budget/project_costs.quantile(0.75) for budget in budgets],
    'Homes_High': [budget/project_costs.quantile(0.25) for budget in budgets],
    'Homes_All_At_30_Percent': [budget/(city_cost+extra_for_30) for budget in budgets]
}).round(0).astype(int)

print(f'\nCity cost per home with 4% credits: ${city_cost:,.0f} ({len(four_percent)} projects)')
print(f'Extra cost per home for the 30% income limit: ${extra_for_30:,.0f}')
print(budget_table.to_string(index=False))

#Maps

print('\nDrawing maps and charts...')

left,bottom,right,top=city_tracts.total_bounds
margin=1500

#Main freeways
road_file=download_file(f'{tiger_url}/PRISECROADS/tl_2024_48_prisecroads.zip',
                        download_folder/'tl_2024_48_prisecroads.zip')
roads=gpd.read_file(road_file).to_crs(map_crs)
road_names=roads['FULLNAME'].fillna('')
freeways=roads[
    (road_names.str.match(r'I- (10|45|69|610)( |$)')
     | road_names.str.contains('Sam Houston|Beltway 8|Loop 610'))
    & ~road_names.str.contains('Hov')
]
freeways=gpd.clip(freeways, (left-margin, bottom-margin, right+margin, top+margin))

#Label spots, latitude and longitude
neighborhoods={
    'Downtown': (29.757,-95.365), 'Greenspoint': (29.943,-95.412),
    'Gulfton': (29.712,-95.482), 'Alief': (29.690,-95.592),
    'Kingwood': (30.052,-95.185), 'Clear Lake': (29.578,-95.120),
    'Acres Homes': (29.868,-95.437), 'Sunnyside': (29.657,-95.360)
}
district_labels={
    'A': (29.825,-95.545), 'B': (29.870,-95.290), 'C': (29.798,-95.425),
    'D': (29.625,-95.365), 'E': (30.070,-95.195), 'F': (29.708,-95.610),
    'G': (29.765,-95.590), 'H': (29.815,-95.363), 'I': (29.725,-95.265),
    'J': (29.695,-95.510), 'K': (29.625,-95.470)
}

def add_labels(ax, labels, weight, size):
    outline=[effects.withStroke(linewidth=3, foreground='white')]
    latitudes=[spot[0] for spot in labels.values()]
    longitudes=[spot[1] for spot in labels.values()]
    points=gpd.GeoSeries(gpd.points_from_xy(longitudes, latitudes), crs=gps_crs).to_crs(map_crs)
    for name, point in zip(labels, points):
        ax.text(point.x, point.y, name, fontsize=size, fontweight=weight,
                ha='center', va='center', zorder=8, path_effects=outline)

def finish_map(fig, ax, title, legend_items, legend_columns, file_name):
    ax.set_xlim(left-margin, right+margin)
    ax.set_ylim(bottom-margin, top+margin)
    ax.set_aspect('equal')
    ax.set_axis_off()
    ax.set_title(title)
    fig.legend(handles=legend_items, loc='outside lower left', ncols=legend_columns)
    fig.savefig(output_folder/file_name, dpi=220)
    plt.close(fig)

#Map 1: need and new building
group_colors=dict(zip(tract_groups, [rust,orange,light_gray,gray]))

fig,ax=plt.subplots(figsize=(7.6,8.6), layout='constrained')
legend_items=[]
for group in tract_groups:
    row=group_table.loc[group]
    tracts[tracts['Tract_Group']==group].plot(
        ax=ax, color=group_colors[group], edgecolor='white', linewidth=0.2)
    legend_items.append(Patch(
        facecolor=group_colors[group], edgecolor='#666666', linewidth=0.4,
        label=f"{group}: {row['Tracts']:.0f} tracts, "
              f"{row['Severe_Percent']:.0f}% of severely burdened renters, "
              f"{row['New_Homes_Percent']:.0f}% of new homes"))

freeways.plot(ax=ax, color=dark_gray, linewidth=0.7, zorder=3)
city_tracts.dissolve().boundary.plot(ax=ax, color=dark_gray, linewidth=0.4, zorder=4)
add_labels(ax, neighborhoods, 'normal', 10)
legend_items.append(Line2D([], [], color=dark_gray, linewidth=1, label='Freeways'))

finish_map(fig, ax,
           "103 tracts hold 30% of Houston’s hardest-pressed renters\n"
           "but only 3% of its homes built since 2010",
           legend_items, 1, 'map_need_vs_building.png')

#Map 2: subsidized homes over need
#Trim districts to the mapped tracts and drop small slivers
mapped_area=gpd.GeoDataFrame(geometry=[city_tracts.buffer(5).union_all()], crs=map_crs)
district_lines=gpd.clip(districts, mapped_area).explode()
district_lines=district_lines[district_lines.area>2e6]

def dot_size(homes):
    return homes/6+4

def dot_legend(homes):
    return Line2D([], [], marker='o', linestyle='', color=blue, markeredgecolor='white',
                  markeredgewidth=0.4, markersize=dot_size(homes)**0.5,
                  label=f'Tax credit apartments, {homes} homes')

fig,ax=plt.subplots(figsize=(7.6,8.7), layout='constrained')
tracts.plot(ax=ax, color='#ECEEF0', edgecolor='white', linewidth=0.2)
tracts[tracts['Tract_Group']==needs_most].plot(
    ax=ax, color='#E9A184', edgecolor='white', linewidth=0.2, zorder=2)
district_lines.boundary.plot(ax=ax, color=dark_gray, linewidth=0.8, zorder=3)
credit_mapped.plot(ax=ax, markersize=dot_size(credit_mapped['Restricted']), color=blue,
                   alpha=0.8, edgecolor='white', linewidth=0.4, zorder=5)
exempt_mapped.plot(ax=ax, marker='^', markersize=22, color='none',
                   edgecolor='black', linewidth=0.9, zorder=6)
add_labels(ax, district_labels, 'bold', 11)

finish_map(fig, ax,
           'The neediest areas with little new building\n'
           'have the fewest tax credit homes for their need',
           [Patch(facecolor='#E9A184', label='High need, little new building (103 tracts)'),
            dot_legend(50),
            dot_legend(300),
            Line2D([], [], marker='^', linestyle='', markerfacecolor='none',
                   markeredgecolor='black', markersize=5, label='Tax-exempt apartments'),
            Line2D([], [], color=dark_gray, linewidth=1, label='Council districts, by letter')],
           2, 'map_subsidized_homes.png')

#Charts

#A dollar sign needs a backslash, or matplotlib reads it as math
def dollars(text):
    return text.replace('$', r'\$')

def save_chart(fig, file_name):
    fig.savefig(output_folder/file_name)
    plt.close(fig)

#Chart 1: rent burden by income, ACS 2025 1-year table B25074
burden_file=download_file(f'{census_url}/acsdt1y2025-b25074.dat', download_folder/'acsdt1y2025-b25074.dat')
burden=pd.read_csv(burden_file, sep='|')
burden=burden[burden['GEO_ID']=='1600000US4835000'].iloc[0]

income_bands=['Under $10k','$10k to $20k','$20k to $35k','$35k to $50k',
              '$50k to $75k','$75k to $100k','$100k or more']

#Each income band takes 9 lines: total, 7 rent shares, and not computed
rows=[]
for i, band in enumerate(income_bands):
    line=2+9*i
    rows.append({
        'Income': band,
        'Renters': burden[f'B25074_E{line:03d}'],
        'Burdened': sum(burden[f'B25074_E{line+j:03d}'] for j in range(4,8)),
        'Severe': burden[f'B25074_E{line+7:03d}'],
        'Severe_MOE': burden[f'B25074_M{line+7:03d}']
    })
burden_table=pd.DataFrame(rows)

severe_under_35k=burden_table['Severe'][:3].sum()
severe_share=severe_under_35k/burden_table['Severe'].sum()
print(f'\nSeverely burdened renters earning under $35,000: {severe_under_35k:,.0f} ({severe_share:.0%})')

#In thousands, lowest income at the top
chart=burden_table.set_index('Income').astype(float)[::-1]/1000
labels=[dollars(band) for band in chart.index]
between=chart['Burdened']-chart['Severe']
under_30=chart['Renters']-chart['Burdened']

fig,ax=plt.subplots(figsize=(7,4.4), layout='constrained')
ax.barh(labels, chart['Severe'], color=rust, label='Pays half or more of income in rent')
ax.barh(labels, between, left=chart['Severe'], color=orange, hatch='//',
        edgecolor='white', linewidth=0, label='Pays 30% to half')
ax.barh(labels, under_30, left=chart['Burdened'], color=light_gray,
        label='Pays under 30%, or not computed')
ax.errorbar(chart['Severe'], labels, xerr=chart['Severe_MOE'], fmt='none', ecolor='black',
            linewidth=1, capsize=2.5, label='90% margin, half or more')
ax.set_xlabel('Renter households (thousands)')
ax.set_ylabel('Household income')
ax.set_title(dollars(f'{severe_share:.0%} of renters paying half their income in rent earn under $35,000'))
fig.legend(loc='outside lower center', ncols=2)
save_chart(fig, 'burden_by_income.png')

#Chart 2: rent caps and the market
caps=pd.Series(rent_caps)[::-1]
labels=[f'Capped at {limit}% of area\nmedian income' for limit in caps.index]
rows=np.arange(len(caps))

fig,ax=plt.subplots(figsize=(7,3.7), layout='constrained')
ax.axvspan(median_rent_2br-median_rent_2br_moe, median_rent_2br+median_rent_2br_moe, color=light_gray)
ax.axvline(median_rent_2br, color='black', linewidth=1.2, linestyle='--')
ax.hlines(rows, 0, caps, color=gray, linewidth=2)
ax.scatter(caps, rows, s=70, color=[dark_gray,rust,rust,rust], zorder=3)
for row, rent in zip(rows, caps):
    ax.text(rent-15, row+0.17, dollars(f'${rent:,.0f}'), fontsize=10, ha='right')
ax.text(median_rent_2br+60, 3.2, dollars(f'Median 2-bedroom\nrent, ${median_rent_2br:,}'),
        fontsize=10, va='center')
ax.set_yticks(rows, labels)
ax.set_ylim(-0.5, 3.7)
ax.set_xlim(0, 2150)
ax.set_xticks(range(0, 2001, 500))
ax.xaxis.set_major_formatter('{x:,.0f}')
ax.set_xlabel('Monthly rent for a 2-bedroom home, utilities included (dollars)')
ax.set_title('An 80% income cap allows rents above the Houston median')
save_chart(fig, 'rent_caps_vs_market.png')

#Chart 3: income limits by program
mix_colors=['#8C2D04','#CC5A1E','#F0A56B',light_blue,'#5F7A94','#E3E6E9']
text_colors=['white','white','black','black','white','black']
labels=[f'City-funded new\napartments\n({len(city_new)} projects)',
        f'Tax-exempt\napartments\n({len(complete)} audited)']

fig,ax=plt.subplots(figsize=(7,3.5), layout='constrained')
start=np.zeros(2)
for group, color, text_color in zip(income_groups, mix_colors, text_colors):
    widths=income_mix.loc[group].values
    ax.barh(labels, widths, left=start, height=0.55, color=color, edgecolor='white', label=group)
    for row, width in enumerate(widths):
        if width>4:
            ax.text(start[row]+width/2, row, f'{width:.0f}%', color=text_color,
                    fontsize=10, ha='center', va='center')
    start+=widths
ax.invert_yaxis()
ax.set_xlim(0, 100.5)
ax.set_xlabel('Share of homes (%)')
ax.set_title('Tax exemptions rarely reach renters below 60% of median income')
fig.legend(title='Income limit, as a share of area median income', loc='outside lower center', ncols=3)
save_chart(fig, 'income_limits_by_program.png')

#Chart 4: public money per home
costs=cost_table/1000

fig,ax=plt.subplots(figsize=(7,3.2), layout='constrained')
ax.barh(costs.index, costs['City'], height=0.55, color=rust, label='City-administered money')
ax.barh(costs.index, costs['County'], left=costs['City'], height=0.55, color=orange, hatch='//',
        edgecolor='white', linewidth=0, label='County money')
ax.barh(costs.index, costs['Tax_Credits'], left=costs['City']+costs['County'], height=0.55,
        color=light_blue, label='Federal tax credits over 10 years')
for row, cost in enumerate(costs.itertuples()):
    ax.text(cost.City/2, row, dollars(f'${cost.City:.0f}k'), color='white',
            fontsize=10, ha='center', va='center')
    ax.text(cost.Total-cost.Tax_Credits/2, row, dollars(f'${cost.Tax_Credits:.0f}k'),
            fontsize=10, ha='center', va='center')
    ax.text(cost.Total+4, row, dollars(f'${cost.Total:.0f}k'), va='center')
ax.invert_yaxis()
ax.set_xlim(0, 300)
ax.set_xlabel('Public money per income-restricted home (thousands of dollars)')
ax.set_title(dollars('An affordable home takes about $240k to $260k in public money'))
fig.legend(loc='outside lower center', ncols=3)
save_chart(fig, 'public_cost_per_home.png')

#Summary
print('\nANALYSIS COMPLETE')
print('Files saved in:')
print(output_folder.resolve())
