#Houston Housing Data

#imports
import requests
import pandas as pd
import os

#config
years=range(2015,2025)
state='48'
place='35000'

output_folder='data'
os.makedirs(output_folder, exist_ok=True)

#read API
with open("census_api.txt", 'r') as file:
    api_key=file.read().strip()

#Variables
variables=[
    "NAME",
    "B25106_003E",
    "B25106_007E",
    "B25106_011E",
    "B25106_015E",
    "B25106_019E",
    "B25106_006E",
    "B25106_010E",
    "B25106_014E",
    "B25106_018E",
    "B25106_022E",
    "B25106_025E",
    "B25106_029E",
    "B25106_033E",
    "B25106_037E",
    "B25106_041E",
    "B25106_028E",
    "B25106_032E",
    "B25106_036E",
    "B25106_040E",
    "B25106_044E"
    ]

#API Function
def get_census_data(year):
    url=f"https://api.census.gov/data/{year}/acs/acs5"
    
    params={
       "get": ",".join(variables),
       "for": f"place:{place}",
       "in": f"state:{state}",
       "key":api_key}
    
    response=requests.get(url, params=params, timeout=30)
    
    response.raise_for_status()

    data=response.json()

    df=pd.DataFrame(data[1:],columns=data[0])

    #into numeric
    for col in variables[1:]:
        df[col] = pd.to_numeric(
            df[col],
            errors="coerce")

    #years
    df["year"]=year

    return df

#Retrive years
all_data=[]

for year in years:
    try:
        print(f"Retrieving {year} data...")
        df=get_census_data(year)
        all_data.append(df)
        print(f"{year} completed successfully")
    except Exception as error:
        print(f"Error retrieving {year}: {error}")

#Combine Data
if all_data:
    housing_df=pd.concat(all_data, ignore_index=True)
    housing_df=housing_df.sort_values('year')
    print('\nCombined Housing Dataset:')
    print(housing_df.to_string(index=False))

#Export Data
    output_path=os.path.join(output_folder, 
                             "houston_housing_data_2015_2024.csv")
    housing_df.to_csv(output_path, index=False)
    print("\nDataset saved to:", output_path)
else:
    print("No data was successfully retrieved.")