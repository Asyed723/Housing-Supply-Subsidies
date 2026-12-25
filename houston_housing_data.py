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
B25106_variables=[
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

#Renter Gross Rent as Income
B25070_variables=[
    f"B25070_{i:03d}E"
    for i in range(1, 12)
]

#Owners' Selected Monthly Costs as Percentage of Income (Morgage Status)
B25091_variables=(
    [f"B25091_{i:03d}E" for i in range(1,13)]+
    [f"B25091_{i:03d}E" for i in range(13,24)]
)

#Combine Variables

variables=(B25106_variables
    +B25070_variables
    +B25091_variables)


#Variable Labels
variable_labels={
    "NAME": "Geography",
    #B25106 Homeowners
    "B25106_003E": "Owners_Income_Under_20K",
    "B25106_006E": "Owners_Under_20K_Cost_Burdened",
    "B25106_007E": "Owners_Income_20K_35K",
    "B25106_010E": "Owners_20K_35K_Cost_Burdened",
    "B25106_011E": "Owners_Income_35K_50K",
    "B25106_014E": "Owners_35K_50K_Cost_Burdened",
    "B25106_015E": "Owners_Income_50K_75K",
    "B25106_018E": "Owners_50K_75K_Cost_Burdened",
    "B25106_019E": "Owners_Income_75K_Plus",
    "B25106_022E": "Owners_75K_Plus_Cost_Burdened",

    #B25106 Renters
    "B25106_025E": "Renters_Income_Under_20K",
    "B25106_028E": "Renters_Under_20K_Cost_Burdened",
    "B25106_029E": "Renters_Income_20K_35K",
    "B25106_032E": "Renters_20K_35K_Cost_Burdened",
    "B25106_033E": "Renters_Income_35K_50K",
    "B25106_036E": "Renters_35K_50K_Cost_Burdened",
    "B25106_037E": "Renters_Income_50K_75K",
    "B25106_040E": "Renters_50K_75K_Cost_Burdened",
    "B25106_041E": "Renters_Income_75K_Plus",
    "B25106_044E": "Renters_75K_Plus_Cost_Burdened",

    #B25070 Renters
    "B25070_001E": "Renters_Total",
    "B25070_002E": "Renters_Under_10_Percent",
    "B25070_003E": "Renters_10_15_Percent",
    "B25070_004E": "Renters_15_20_Percent",
    "B25070_005E": "Renters_20_25_Percent",
    "B25070_006E": "Renters_25_30_Percent",
    "B25070_007E": "Renters_30_35_Percent",
    "B25070_008E": "Renters_35_40_Percent",
    "B25070_009E": "Renters_40_50_Percent",
    "B25070_010E": "Renters_50_Percent_Plus",
    "B25070_011E": "Renters_Not_Computed",

    #B25091 Homeowners with mortgage
    "B25091_001E": "Owners_Total",
    "B25091_002E": "Owners_With_Mortgage_Total",
    "B25091_003E": "Owners_Mortgage_Under_10_Percent",
    "B25091_004E": "Owners_Mortgage_10_15_Percent",
    "B25091_005E": "Owners_Mortgage_15_20_Percent",
    "B25091_006E": "Owners_Mortgage_20_25_Percent",
    "B25091_007E": "Owners_Mortgage_25_30_Percent",
    "B25091_008E": "Owners_Mortgage_30_35_Percent",
    "B25091_009E": "Owners_Mortgage_35_40_Percent",
    "B25091_010E": "Owners_Mortgage_40_50_Percent",
    "B25091_011E": "Owners_Mortgage_50_Percent_Plus",
    "B25091_012E": "Owners_Mortgage_Not_Computed",

    #B25091 Homeowners without mortgage
    "B25091_013E": "Owners_Without_Mortgage_Total",
    "B25091_014E": "Owners_No_Mortgage_Under_10_Percent",
    "B25091_015E": "Owners_No_Mortgage_10_15_Percent",
    "B25091_016E": "Owners_No_Mortgage_15_20_Percent",
    "B25091_017E": "Owners_No_Mortgage_20_25_Percent",
    "B25091_018E": "Owners_No_Mortgage_25_30_Percent",
    "B25091_019E": "Owners_No_Mortgage_30_35_Percent",
    "B25091_020E": "Owners_No_Mortgage_35_40_Percent",
    "B25091_021E": "Owners_No_Mortgage_40_50_Percent",
    "B25091_022E": "Owners_No_Mortgage_50_Percent_Plus",
    "B25091_023E": "Owners_No_Mortgage_Not_Computed"
}

#API Function
def get_census_data(year,endpoint, requested_variables):
    url=f"https://api.census.gov/data/{year}/acs/{endpoint}"
    
    variable_batches=[
       requested_variables[i:i + 49]
       for i in range(0, len(requested_variables), 49)
    ]
    
    all_batches=[]
    
    for batch in variable_batches:
        batch_with_name=["NAME"] + [
            col for col in batch if col != "NAME"
        ]
        
        params={
            "get": ",".join(batch_with_name),
            "for": f"place:{place}",
            "in": f"state:{state}",
            "key": api_key}
        
        response = requests.get(url, params=params, timeout=30)
        data=response.json()
        df=pd.DataFrame(data[1:], columns=data[0])
        
        for col in batch:
            if col != "NAME":
                df[col] = pd.to_numeric(df[col], errors="coerce")

        all_batches.append(df)
        
        final_df = all_batches[0]

    #Merge
    for batch_df in all_batches[1:]:
        final_df = final_df.merge(
            batch_df,
            on=["NAME", "state", "place"],
            how="inner"
        )

    final_df["year"] = year
    return final_df

#Retrieve years
all_data=[]

for year in years:
    try:
        print(f"\nRetrieving {year} data...")
        df = get_census_data(year, "acs5", variables)
        all_data.append(df)
        print(f"{year} completed successfully.")
    except Exception as error:
        print(f"Error retrieving {year}: {error}")

if all_data:
    combined_df = pd.concat(all_data, ignore_index=True)
    combined_df = combined_df.rename(columns=variable_labels)
    output_path = os.path.join(
        output_folder,
        "houston_housing_data_2015_2024.csv"
    )
    combined_df.to_csv(output_path, index=False)
    print(f"\nData successfully saved to: {output_path}")

else:
    print("No data was successfully retrieved.")