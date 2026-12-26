#Houston Building Permits and Housing Supply

#imports
import csv
import io
import os
import requests
import pandas as pd

#config
permit_years=range(2015,2026)
stock_years=range(2015,2025)
state='48'
place='35000'

output_folder='data'
os.makedirs(output_folder, exist_ok=True)

#read API
with open("census_api.txt", 'r') as file:
    api_key=file.read().strip()

#Building Permits Survey, annual place files for the South region
#Layout: www2.census.gov/econ/bps/Documentation/placeasc.pdf
permit_url="https://www2.census.gov/econ/bps/Place/South%20Region/so{year}a.txt"

#Column positions in the annual files (counting from 0)
state_column=1
place_column=5
months_column=15
name_column=16

#Each building type: buildings, units, value in dollars
#include Census estimates for any months a city did not report
building_types={
    "Single_Family": 17,
    "Two_Units": 20,
    "Three_Four_Units": 23,
    "Five_Plus_Units": 26
}

#Units the city actually reported, with no estimates
reported_types={
    "Single_Family": 29,
    "Two_Units": 32,
    "Three_Four_Units": 35,
    "Five_Plus_Units": 38
}

#Housing Stock and Vacancy (ACS 5-year)
stock_labels={
    "B25002_001E": "Housing_Units_Total",
    "B25002_002E": "Housing_Units_Occupied",
    "B25002_003E": "Housing_Units_Vacant",
    "B25003_002E": "Owner_Households",
    "B25003_003E": "Renter_Households",
    "B25004_002E": "Vacant_For_Rent",
    "B25004_003E": "Rented_Not_Occupied"
}

def to_number(text):
    text=text.strip().replace(",","")
    return int(text) if text else 0

#Permit Functions
def read_permit_text(text, year):
    matches=[
        row for row in csv.reader(io.StringIO(text))
        if len(row)>place_column
        and row[state_column].strip()==state
        and row[place_column].strip()==place
    ]

    if len(matches)!=1:
        raise ValueError(f"expected 1 Houston row, found {len(matches)}")

    row=matches[0]

    if len(row)<41 or "houston" not in row[name_column].lower():
        raise ValueError("file layout is not the one this script expects")

    record={
        "year": year,
        "Place_Name": row[name_column].strip(),
        "Months_Reported": to_number(row[months_column])
    }

    for name, start in building_types.items():
        record[f"{name}_Buildings"]=to_number(row[start])
        record[f"{name}_Units"]=to_number(row[start+1])
        record[f"{name}_Value"]=to_number(row[start+2])

    record["Multifamily_Units"]=(
        record["Two_Units_Units"]
        +record["Three_Four_Units_Units"]
        +record["Five_Plus_Units_Units"]
    )
    record["Total_Units"]=record["Single_Family_Units"]+record["Multifamily_Units"]
    record["Total_Units_Reported_Only"]=sum(
        to_number(row[start+1]) for start in reported_types.values()
    )

    return record

def get_permits(year):
    response=requests.get(permit_url.format(year=year), timeout=120)
    if response.status_code!=200:
        raise ValueError(f"HTTP {response.status_code}")
    return read_permit_text(response.text, year)

#Housing Stock Function
def get_housing_stock(year):
    params={
        "get": ",".join(["NAME"]+list(stock_labels)),
        "for": f"place:{place}",
        "in": f"state:{state}",
        "key": api_key
    }
    url=f"https://api.census.gov/data/{year}/acs/acs5"
    response=requests.get(url, params=params, timeout=60)
    if response.status_code!=200:
        raise ValueError(f"HTTP {response.status_code}")
    data=response.json()
    df=pd.DataFrame(data[1:], columns=data[0]).rename(columns=stock_labels)

    for col in stock_labels.values():
        df[col]=pd.to_numeric(df[col], errors="coerce")

    df["Vacancy_Rate_Percent"]=(
        df["Housing_Units_Vacant"]/df["Housing_Units_Total"]*100
    ).round(1)
    #Rental vacancy: homes for rent as a share of all rental homes
    df["Rental_Vacancy_Rate_Percent"]=(
        df["Vacant_For_Rent"]
        /(df["Renter_Households"]+df["Rented_Not_Occupied"]+df["Vacant_For_Rent"])*100
    ).round(1)
    df["year"]=year
    return df

#Retrieve years
#Only the error type is printed, because a full error can contain the API key
def retrieve(years, function, name):
    results=[]
    missing=[]
    for year in years:
        try:
            results.append(function(year))
            print(f"{name} {year} completed successfully.")
        except ValueError as error:
            missing.append(year)
            print(f"{name} {year} FAILED: {error}")
        except requests.RequestException as error:
            missing.append(year)
            print(f"{name} {year} FAILED: {type(error).__name__}")
    if missing:
        print(f"\nWARNING: {name} is missing {missing}")
    return results

def main():
    permits=retrieve(permit_years, get_permits, "Permits")
    if permits:
        permits_df=pd.DataFrame(permits)
        permits_df["Multifamily_Share_Percent"]=(
            permits_df["Multifamily_Units"]/permits_df["Total_Units"]*100
        ).round(1)
        path=os.path.join(output_folder, "houston_building_permits.csv")
        permits_df.to_csv(path, index=False)
        print(f"\nPermits saved to: {path}\n")
        print(permits_df[["year","Months_Reported","Single_Family_Units",
                          "Multifamily_Units","Total_Units"]].to_string(index=False))

    stock=retrieve(stock_years, get_housing_stock, "Housing stock")
    if stock:
        stock_df=pd.concat(stock, ignore_index=True)
        path=os.path.join(output_folder, "houston_housing_stock.csv")
        stock_df.to_csv(path, index=False)
        print(f"\nHousing stock saved to: {path}\n")
        print(stock_df[["year","Housing_Units_Total","Vacancy_Rate_Percent",
                        "Rental_Vacancy_Rate_Percent"]].to_string(index=False))

if __name__=="__main__":
    main()
