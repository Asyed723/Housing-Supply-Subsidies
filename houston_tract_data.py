#Houston Tract Data: Rent, Income, Cost Burden and New Housing

#Run houston_geo_shapes.py first, this script reads the shapefiles it saves

#imports
import os
import requests
import numpy as np
import pandas as pd
import geopandas as gpd

#config
year=2024
state='48'

#A tract counts as Houston when at least this share of its area is in the city
minimum_share=0.5

output_folder='data'
city_file='data/geography/houston_city/houston_city.shp'
tract_file='data/geography/houston_tracts/houston_tracts.shp'
city_data_file='data/houston_housing_data_2015_2024.csv'

#Texas map projection in meters, needed to measure area
area_crs='EPSG:32139'

#Variable Labels
#Codes ending in E are estimates, codes ending in M are margins of error (90%)
variable_labels={
    "B01003_001E": "Population",
    "B19013_001E": "Median_Household_Income",
    "B19013_001M": "Median_Household_Income_MOE",
    "B25119_003E": "Median_Renter_Income",
    "B25119_003M": "Median_Renter_Income_MOE",
    "B25064_001E": "Median_Gross_Rent",
    "B25064_001M": "Median_Gross_Rent_MOE",

    #Housing stock
    "B25002_001E": "Housing_Units_Total",
    "B25002_003E": "Housing_Units_Vacant",
    "B25034_002E": "Units_Built_2020_Or_Later",
    "B25034_003E": "Units_Built_2010_2019",

    #B25070 Renters
    "B25070_001E": "Renters_Total",
    "B25070_007E": "Renters_30_35_Percent",
    "B25070_008E": "Renters_35_40_Percent",
    "B25070_009E": "Renters_40_50_Percent",
    "B25070_010E": "Renters_50_Percent_Plus",
    "B25070_011E": "Renters_Not_Computed",
    "B25070_001M": "Renters_Total_MOE",
    "B25070_007M": "Renters_30_35_Percent_MOE",
    "B25070_008M": "Renters_35_40_Percent_MOE",
    "B25070_009M": "Renters_40_50_Percent_MOE",
    "B25070_010M": "Renters_50_Percent_Plus_MOE",
    "B25070_011M": "Renters_Not_Computed_MOE",

    #B25091 Homeowners
    "B25091_001E": "Owners_Total",
    "B25091_008E": "Owners_Mortgage_30_35_Percent",
    "B25091_009E": "Owners_Mortgage_35_40_Percent",
    "B25091_010E": "Owners_Mortgage_40_50_Percent",
    "B25091_011E": "Owners_Mortgage_50_Percent_Plus",
    "B25091_012E": "Owners_Mortgage_Not_Computed",
    "B25091_019E": "Owners_No_Mortgage_30_35_Percent",
    "B25091_020E": "Owners_No_Mortgage_35_40_Percent",
    "B25091_021E": "Owners_No_Mortgage_40_50_Percent",
    "B25091_022E": "Owners_No_Mortgage_50_Percent_Plus",
    "B25091_023E": "Owners_No_Mortgage_Not_Computed"
}

renter_burden=["Renters_30_35_Percent","Renters_35_40_Percent",
               "Renters_40_50_Percent","Renters_50_Percent_Plus"]

owner_burden=[name for name in variable_labels.values()
              if name.startswith("Owners_")
              and name not in ("Owners_Total","Owners_Mortgage_Not_Computed",
                               "Owners_No_Mortgage_Not_Computed")]

#Share of each tract inside the city
def get_tract_shares():
    city=gpd.read_file(city_file).to_crs(area_crs)
    tracts=gpd.read_file(tract_file)
    projected=tracts.to_crs(area_crs)
    inside=projected.geometry.intersection(city.geometry.union_all())
    tracts["Share_In_Houston"]=(inside.area/projected.geometry.area).round(4)
    tracts["In_Houston"]=tracts["Share_In_Houston"]>=minimum_share
    return tracts[["GEOID","COUNTYFP","NAMELSAD","Share_In_Houston","In_Houston","geometry"]]

#API Function
def get_county_tracts(county, api_key):
    params={
        "get": ",".join(["NAME"]+list(variable_labels)),
        "for": "tract:*",
        "in": f"state:{state} county:{county}",
        "key": api_key
    }
    url=f"https://api.census.gov/data/{year}/acs/acs5"
    #The full error is not shown, because it can contain the API key
    try:
        response=requests.get(url, params=params, timeout=120)
    except requests.RequestException as error:
        raise SystemExit(f"County {county} failed: {type(error).__name__}") from None
    if response.status_code!=200:
        raise SystemExit(f"County {county} failed: HTTP {response.status_code}")
    data=response.json()
    df=pd.DataFrame(data[1:], columns=data[0])
    df["GEOID"]=df["state"]+df["county"]+df["tract"]
    return df

def clean_census_data(df):
    df=df.rename(columns=variable_labels)
    for col in variable_labels.values():
        df[col]=pd.to_numeric(df[col], errors="coerce")
        #Census uses large negative numbers to mean "no estimate"
        df[col]=df[col].where(df[col]>=0)
    return df[["GEOID"]+list(variable_labels.values())]

#Cost Burden: 30% or more of income spent on housing
def add_measures(df):
    burdened=df[renter_burden].sum(axis=1, min_count=4)
    counted=(df["Renters_Total"]-df["Renters_Not_Computed"]).replace(0, np.nan)
    share=burdened/counted
    df["Renters_Cost_Burdened"]=burdened
    df["Renters_Burden_Percent"]=(share*100).round(1)
    df["Renters_Severe_Burden_Percent"]=(
        df["Renters_50_Percent_Plus"]/counted*100
    ).round(1)

    #Margin of error for the renter share (Census Bureau formula for proportions)
    top=sum(df[f"{name}_MOE"]**2 for name in renter_burden)
    bottom=df["Renters_Total_MOE"]**2+df["Renters_Not_Computed_MOE"]**2
    inside=top-share**2*bottom
    inside=inside.where(inside>=0, top+share**2*bottom)
    df["Renters_Burden_Percent_MOE"]=(np.sqrt(inside)/counted*100).round(1)

    owners_counted=(
        df["Owners_Total"]-df["Owners_Mortgage_Not_Computed"]
        -df["Owners_No_Mortgage_Not_Computed"]
    ).replace(0, np.nan)
    df["Owners_Cost_Burdened"]=df[owner_burden].sum(axis=1, min_count=8)
    df["Owners_Burden_Percent"]=(
        df["Owners_Cost_Burdened"]/owners_counted*100
    ).round(1)

    units=df["Housing_Units_Total"].replace(0, np.nan)
    df["Vacancy_Rate_Percent"]=(df["Housing_Units_Vacant"]/units*100).round(1)
    df["Built_2020_Or_Later_Percent"]=(
        df["Units_Built_2020_Or_Later"]/units*100
    ).round(1)
    return df

#Compare the tract totals with the citywide numbers from houston_housing_data.py
def compare_with_city(result):
    if not os.path.exists(city_data_file):
        print("Citywide file not found, comparison skipped.")
        return
    city=pd.read_csv(city_data_file)
    city=city[city["year"]==year]
    if city.empty:
        print(f"Citywide file has no {year} row, comparison skipped.")
        return
    print("\nTract totals compared with the citywide count:")
    for col in ["Renters_Total","Owners_Total"]:
        citywide=city[col].iloc[0]
        kept=result.loc[result["In_Houston"], col].sum()
        weighted=(result[col]*result["Share_In_Houston"]).sum()
        print(f"{col}: city {citywide:,.0f}, "
              f"tracts kept {kept:,.0f} ({kept/citywide-1:+.1%}), "
              f"every tract weighted by share {weighted:,.0f} ({weighted/citywide-1:+.1%})")

def main():
    with open("census_api.txt", 'r') as file:
        api_key=file.read().strip()

    shares=get_tract_shares()
    print(f"Tracts touching Houston: {len(shares)}")
    print(f"Tracts at least {minimum_share:.0%} inside: {shares['In_Houston'].sum()}")

    counties=sorted(shares["COUNTYFP"].unique())
    raw=pd.concat([get_county_tracts(county, api_key) for county in counties],
                  ignore_index=True)
    census=add_measures(clean_census_data(raw))

    result=shares.merge(census, on="GEOID", how="left", validate="one_to_one")
    missing=result["Population"].isna().sum()
    if missing:
        print(f"WARNING: {missing} tracts have no Census data")

    #Save every tract, so the cutoff can be changed later
    csv_path=os.path.join(output_folder, f"houston_tract_data_{year}.csv")
    map_path=os.path.join(output_folder, f"houston_tract_data_{year}.gpkg")
    result.drop(columns="geometry").to_csv(csv_path, index=False)
    result.to_file(map_path, driver="GPKG")

    compare_with_city(result)
    print(f"\nTable saved to: {csv_path}")
    print(f"Map file saved to: {map_path}")

if __name__=="__main__":
    main()
