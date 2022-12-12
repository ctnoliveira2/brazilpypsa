# -*- coding:utf-8 -*-

__version__ = '0.1.0'
__maintainer__ = 'Ying Deng 14.04.2022'
__authors__ = 'Ying Deng'
__credits__ = ''
__email__ = 'Ying.Deng@dlr.de'
__date__ = '02.05.2021'
__status__ = 'dev'  # options are: dev, test, prod
__copyright__ = 'DLR'

import glob
import os

from power_plants.get_installed_capacity import read_aneel_raw
from utility_for_data import delete_accents_pt_words_in_series
from utility_for_data import hourly_timestamp_for_given_year

# TODO: finalize the doc

""" A module-level docstring
This is to analyze the installed capacity of the dataset from different Brazilian institutions aiming to know the 
numerical gap between them. 
In the end, ANEEL SIGA dataset is used as the source for the power plants infrastructure in the model, while the ONS_Cap 
datasets used for the validation
"""
import geopandas as gpd
import numpy as np
import pandas as pd

from grid.prepare_grid import read_shp_power_plants_from_epe
from node.create_node import get_node_by_state
from power_plants.get_installed_capacity import get_installed_cap_per_plant_aneel
from power_plants.get_installed_capacity import get_installed_cap_per_type_state_aneel
from utility_for_data import create_folder
from utility_for_data import sin_state_region_mapping
from utility_for_data import translate_pt_to_en_df


def read_ons_cap(year):
    """Monthly installed capacity for different power plants type and regions for a given year from ONS
    Args:
        - year: int, base year of the data

    Returns:
        - dataset: pd.DataFrame

    Notes
        - the installed capacity on December is regarded as the installed capacity for the year
        - ONS used technology classification
        -----------------------------------------------
        | Tipo de Unina        |       Combustivel   |
        ----------------------------------------------
        Eolica                      Eolica
        Hidreletrica                Hidraulica
        Nuclear                     Nuclear
        Solar                       Fotovoltatica
        Termica                     Biomassa, Carvao, Carvao mineral, Gas, Gas natural, Gas Natura, Oleo Combustivel,
                                    Ole Diesel, Petroleo, Residuos Industrials
    """
    filename = 'raw/raw_2006_2020_Simples_Capacidade_Instalada_Full_Data_data.csv'
    # use index_col = 2 and .reset_index() is to set the column of 'Din Instante' to be Datetime[64] and column name
    # translated to 'time'
    dataset = pd.read_csv(filename, sep=';',
                          usecols=[4, 6, 8, 9, 16],
                          index_col=3,  # assign column 'Din Instante' (translated to 'time' later)
                          decimal=',',
                          parse_dates=True
                          ).reset_index()
    # translate the words in PT to EN
    dataset = translate_pt_to_en_df(dataset, 'column_ons')

    # select the dataset for the given year at December
    dataset = dataset[(dataset['time'].dt.year == int(year)) & (dataset['time'].dt.month == 12)]
    create_folder('resource')
    dataset.to_csv(f'resource/ONS_installed_capacity_{year}.csv', index=False)
    return dataset


def get_state_from_plant_id(plant):
    """Derive the state information from the plant_id for EPE Webmap dataset
    Args:
        - plant: gpd.GeoDataFrame or pd.DataFrame with column plant_id (and geometry)
    """
    # derive the info of state from plant_id
    plant['state'] = plant['plant_id'].str[7:9]
    if isinstance(plant, gpd.GeoDataFrame):
        # fill the missing nan in state (missing 'plant_id')
        empty_plant_id = plant[plant['state'].isna()]
        # get the belonging state through location projection
        state_polygon = get_node_by_state()
        plant['state'] = plant['state'].fillna(
            gpd.sjoin(empty_plant_id, state_polygon, how="left", predicate='intersects')['name'])

    return plant


def sum_cap_based_on_ons_plant_type(df, map_dict_name):
    """Aggregate installed capacity in the EPE/ANEEL dataset based on the classification of power plant type defined in ONS
    Args
        - df: DataFrame, pivot format
            - columns: plant type
            - index: state
            - values: capacity [MW]
        - map_dict_name: str, name of the map dict used. Only name in mapping is supported
    Returns
        - summed: pd.DataFrame
    Notes:
        the mapping between EPE/ANEEL and ONS follows:
              ----------------------------------------------------------------
                plant type of each data source (default -> refine = False)
              ----------------------------------------------------------------
              data source:    ONS               EPE                   ANEEL
              ----------------------------------------------------------------
              plant type:   solar_pv          solar_pv              solar_pv
                            on_wind           on_wind               on_wind
                            nuclear           nuclear               nuclear
                            thermal           biomass_thermal       thermal
                                              fossil_thermal
                            hydro             small_hydro           small_hydro
                                              mini_hydro            mini_hydro
                                              hydro                 hydro
                                                                    wave
              ----------------------------------------------------------------
    epe_ons_type_map: dict, plant type map between ONS and EPE
                    - key: the group of classification in ONS
                    - value: the corresponding plant type in EPE
    aneel_ons_type_map_default: dict, plant type map between ONS and ANEEL.
                                (df = get_installed_cap_per_type_state_aneel(refine=False))
                    - key: the group of classification in ONS
                    - value: the corresponding plant type in ANEEL
    aneel_ons_type_map_refined: dict, plant type map between ONS and ANEEL.
                                (df = get_installed_cap_per_type_state_aneel(refine=True))
                    - key: the group of classification in ONS
                    - value: the corresponding plant type in ANEEL
    """

    epe_ons_type_map = {'hydro': ['hydro', 'small_hydro', 'mini_hydro'],
                        'thermal': ['biomass_thermal', 'fossil_thermal'],
                        'on_wind': 'on_wind',
                        'solar_pv': 'solar_pv',
                        'nuclear': 'nuclear'}

    aneel_ons_type_map_default = {'hydro': ['hydro', 'small_hydro', 'mini_hydro'],
                                  'thermal': 'thermal',
                                  'on_wind': 'on_wind',
                                  'solar_pv': 'solar_pv',
                                  'nuclear': 'nuclear'}

    aneel_ons_type_map_refined = {'hydro': ['hydro', 'small_hydro', 'mini_hydro'],
                                  'thermal': ['oil', 'gas', 'coal', 'biomass'],
                                  'on_wind': 'on_wind',
                                  'solar_pv': 'solar_pv',
                                  'nuclear': 'nuclear'}

    mapping = {'epe_ons_type_map': epe_ons_type_map,
               'aneel_ons_type_map_default': aneel_ons_type_map_default,
               'aneel_ons_type_map_refined': aneel_ons_type_map_refined}

    if map_dict_name not in ['epe_ons_type_map', 'aneel_ons_type_map_default', 'aneel_ons_type_map_refined']:
        assert 'name of mapping dict given, parameter map_dict_name, is wrong'
    else:
        summed = pd.DataFrame()
        for k, v in mapping[map_dict_name].items():
            if isinstance(v, list):
                try:
                    summed[k] = df[v].sum(axis=1)
                # to avoid the keyError when some plant type is filtered due to the "regime" or "start_time"
                except KeyError:
                    pass

            if isinstance(v, str):
                try:
                    summed[k] = df[v]
                except KeyError:
                    pass
        return summed


def get_epe_per_plant_installed_cap(year):
    # select the data with the phase of operation
    plant = read_shp_power_plants_from_epe().query('phase == "operation"')
    plant = plant[plant['start_time'].dt.year <= int(year)]
    return plant


def compare_plant_number_epe_aneel_ons_cap(year):
    """Compare the number of plants in ANEEL, ONS_cap, EPE

    Notes:
        - the EPE dataset don't have "base_year", we made assumption based on the "start_time" (complete in EPE dataset)
        - plant type of each data source -> for comparison, we aggregate the plant type according to ONS
            harmonised      ONS               EPE                   ANEEL
            solar_pv      solar_pv          solar_pv              solar_pv
            on_wind       on_wind           on_wind               on_wind
            nuclear       nuclear           nuclear               nuclear
            thermal       thermal           biomass_thermal       thermal
                                            fossil_thermal
            hydro         hydro             small_hydro           small_hydro
                          hydro_pump        mini_hydro            mini_hydro
                                            hydro                 hydro
                                                                  wave
    """
    # get power plants (plant type, plant id, and plant name) from different source
    # from ONS installed capacity
    plant_nm_ons_cap = read_ons_cap(year)[['type', 'plant_name']]
    # from EPE installed capacity
    plant_nm_id_epe = get_epe_per_plant_installed_cap(year)[['type', 'plant_name', 'plant_id']].drop_duplicates()
    # from ANEEL installed capacity
    plant_id_aneel = get_installed_cap_per_plant_aneel(base_year=year,
                                                       current=True)[['type', 'plant_id']].drop_duplicates()

    # compare the number of plants for each plant type
    nu_plant_ons_cap = plant_nm_ons_cap.groupby('type').count().astype('int32').squeeze()
    nu_plant_ons_cap.name = 'ONS_cap'
    nu_plant_epe = plant_nm_id_epe[['type', 'plant_id']].groupby('type').count().astype('int32').squeeze()
    nu_plant_epe.name = 'EPE'
    nu_plant_aneel = plant_id_aneel[['type', 'plant_id']].groupby('type').count().astype('int32').squeeze()
    nu_plant_aneel.name = 'ANEEL'

    # sum the results based on the type classification of ONS
    nu_plant_epe.loc['hydro'] = nu_plant_epe[nu_plant_epe.index.isin(['hydro', 'small_hydro', 'mini_hydro'])].sum()
    nu_plant_epe.loc['thermal'] = nu_plant_epe[nu_plant_epe.index.isin(['biomass_thermal', 'fossil_thermal'])].sum()
    nu_plant_epe = nu_plant_epe.drop(['small_hydro', 'mini_hydro', 'biomass_thermal', 'fossil_thermal'])

    # Ying's note: wave is considered as mini_hydro
    # Ying's note: note the plants for comparison has the phase of "operation" ->
    # trace back the "operation" is assumed for ANEEL dataset
    nu_plant_aneel.loc['hydro'] = nu_plant_aneel[
        nu_plant_aneel.index.isin(['hydro', 'small_hydro', 'mini_hydro'])].sum()
    nu_plant_aneel = nu_plant_aneel.drop(['small_hydro', 'mini_hydro'])
    nu_plant_aneel['thermal'] = nu_plant_aneel[nu_plant_aneel.index.isin(['biomass', 'gas', 'coal', 'oil'])].sum()
    nu_plant_aneel = nu_plant_aneel.drop(['biomass', 'gas', 'coal', 'oil'])

    # get the summary of difference between source
    nu_plant_combined = pd.concat([nu_plant_epe, nu_plant_aneel, nu_plant_ons_cap], axis=1)
    nu_plant_combined.loc['total', :] = nu_plant_combined.sum()

    return nu_plant_combined


def aggregate_epe_cap_on_ons_plant_type(year):
    """Combine types of power plants in EPE dataset based on the classification in ONS
    Args:
        - base_year: int
    Returns:
        - epe_agg: pd.DataFrame
    """
    # read installed capacity per states per plant type from ANEEL
    data = get_epe_per_plant_installed_cap(year)

    # derive the state information from the plant_id
    data = get_state_from_plant_id(data)

    # get installed capacity per states per plant type
    data = data[['state', 'type', 'capacity']].groupby(['state', 'type']
                                                       ).sum().reset_index().pivot_table(index='state',
                                                                                         columns='type',
                                                                                         values='capacity').fillna(0)
    # sum capacity based on the type defined in ONS
    epe_agg = sum_cap_based_on_ons_plant_type(data, 'epe_ons_type_map')
    return epe_agg


def aggregate_aneel_cap_on_ons_plant_type(year):
    """Combine types of power plants in ANEEL dataset based on the classification in ONS
    Args:
        year: int, the reference year
    Returns:
        - aneel_agg, pd.DataFrame
    Notes:
        - aneel_ons_type_map: dict, map between temp and ANEEL(raw, set refine = False)
                        - key: the group of classification in ONS
                        - value: the corresponding plant type in ANEEL
    """
    # read installed capacity per states per plant type from ANEEL
    data = get_installed_cap_per_type_state_aneel(base_year=year
                                                  ).query("phase=='operation'").pivot_table(index='state',
                                                                                            columns='type',
                                                                                            values='value')
    # the plant type has been refined in get_installed_cap_per_type_state_aneel()-> use "aneel_ons_type_map_refined"
    aneel_agg = sum_cap_based_on_ons_plant_type(data, 'aneel_ons_type_map_refined')
    return aneel_agg


def combine_cap_ons_aneel_epe_per_type_region(year):
    """Combine the dataset of installed capacity from ANEEL-SIGA and ONS at scale (classified by same plant type
    and electric region from SIN)
    Args:
        - base_year: int, to select the year in ONS dataset
    Returns:
        - combined: pd.DataFrame
            - index: MultiIndex, type/region
            - column: 'ANEEL', 'ONS_cap'
            - value: sum of the installed capacity
    """
    # read in installed capacity from ANEEL which is aggregated by power plants type defined in ONS
    aneel = aggregate_aneel_cap_on_ons_plant_type(year)
    # read in installed capacity from EPE which is aggregated by power plants type defined in ONS
    epe = aggregate_epe_cap_on_ons_plant_type(year)

    # further aggregated the installed capacity from ANEEL by the region defined in ONS
    sin = sin_state_region_mapping()
    aneel_to_ons_region = pd.DataFrame()
    for k, v in sin.items():
        aneel_to_ons_region[k] = aneel.reindex(index=v).sum(axis=0)
    aneel_to_ons_region = aneel_to_ons_region.T.unstack()
    aneel_to_ons_region.name = 'ANEEL'

    epe_to_ons_region = pd.DataFrame()
    for k, v in sin.items():
        epe_to_ons_region[k] = epe.reindex(index=v).sum(axis=0)
    epe_to_ons_region = epe_to_ons_region.T.unstack()
    epe_to_ons_region.name = 'EPE'

    # read in the installed capacity from ONS
    # Note: monthly data for the given year
    ons = read_ons_cap(year)
    # Assume the installed capacity on December is the value for the year
    ons = ons[['type', 'region', 'capacity']].groupby(['type', 'region']).sum().squeeze()
    ons.name = 'ONS_cap'

    # combine datasets
    combined = pd.concat([ons, aneel_to_ons_region, epe_to_ons_region], axis=1).fillna(0)
    # drop the rows when value equals to ZERO, which means no installed capacity for the type and state considered
    combined = combined[(combined.T != 0).any()]
    return combined


def compare_cap_ons_aneel_epe_per_type(year):
    """Compare the installed capacity between ONS, EPE Webmap, ANEEL-SIGA for each plant type
    Args:
        year: int, base year of the installed capacity (phase is 'operation')

    Returns:
        diff: pd.DataFrame, statistics summary

    """
    # group by the plant type
    diff = combine_cap_ons_aneel_epe_per_type_region(year).groupby(level=0).sum()

    # to compare the annual difference of installed capacity for each plant type from ANEEL, ONS
    diff['ANEEL-ONS_cap[MW]'] = diff['ANEEL'] - diff['ONS_cap']
    diff['(ANEEL-ONS_cap)/ONS_cap)[%]'] = (diff['ANEEL'] - diff[f'ONS_cap']) / diff['ONS_cap'] * 100

    diff['EPE-ONS_cap[MW]'] = diff['EPE'] - diff['ONS_cap']
    diff['(EPE-ONS_cap)/ONS_cap[%]'] = (diff['EPE'] - diff[f'ONS_cap']) / diff['ONS_cap'] * 100

    return diff


def compare_cap_ons_aneel_epe_per_type_region(year):
    diff = combine_cap_ons_aneel_epe_per_type_region(year)

    # to compare the difference of installed capacity for each plant type from ONS_gen, ANEEL, EPE for each region
    diff['ANEEL-ONS_cap[MW]'] = diff['ANEEL'] - diff['ONS_cap']
    diff['(ANEEL-ONS_cap)/ONS_cap[%]'] = (diff['ANEEL'] - diff['ONS_cap']) / diff['ONS_cap'] * 100

    diff['EPE-ONS_cap[MW]'] = diff['EPE'] - diff['ONS_cap']
    diff['(EPE-ONS_cap)/ONS_cap[%]'] = (diff['EPE'] - diff['ONS_cap']) / diff['ONS_cap'] * 100
    return diff


def compare_epe_aneel_cap_per_type_state(year):
    # the record based on plant_id that only EPE has
    matched_plant, unmatched_plant = match_epe_aneel_cap_per_plant(year)
    diff_epe = unmatched_plant[['type_x', 'capacity_x', 'state_x']].groupby(by=['type_x', 'state_x']).sum().squeeze()
    diff_epe.name = 'EPE_only'

    # the record based on plant_id that only ANEEL has
    diff_aneel = unmatched_plant[['type_y', 'capacity_y', 'state_y']].groupby(
        by=['type_y', 'state_y']).sum().squeeze()
    diff_aneel.name = 'ANEEL_only'

    # the record based on plant_id that both ANEEL and EPE have and with matched capacity
    shared_matched = matched_plant.loc[matched_plant['matched_cap'] == True,
                                       ['type_x', 'capacity_x', 'state_x']].groupby(by=['type_x', 'state_x']
                                                                                    ).sum().squeeze()
    shared_matched.name = 'shared_matched'

    # the record based on plant_id that both ANEEL and EPE have but unmatched capacity
    shared_unmatched = matched_plant.loc[matched_plant['matched_cap'] == False,
                                         ['type_x', 'capacity_x', 'state_x']].groupby(by=['type_x', 'state_x']
                                                                                      ).sum().squeeze()
    shared_unmatched.name = 'shared_unmatched'

    summary = pd.concat([diff_epe, diff_aneel, shared_matched, shared_unmatched], axis=1)
    return summary


def match_epe_aneel_cap_per_plant(year):
    """Match each power plants
    - set the plant type based on EPE
    - 'wave' reminds

    plant type used in EPE and ANEEL (default -> refine = False)

    EPE                   ANEEL
    solar_pv              solar_pv
    on_wind               on_wind
    nuclear               nuclear
    biomass_thermal       thermal
    fossil_thermal
    small_hydro           small_hydro
    mini_hydro            mini_hydro (wave)
    hydro                 hydro
                          wave
    """
    # read in dataset of hydro plants from EPE
    epe_plant = get_epe_per_plant_installed_cap(year)
    # get the information of belonging state of the power plants from 'plant_id'
    epe_plant = get_state_from_plant_id(epe_plant)
    epe_plant = epe_plant[['plant_name', 'type', 'plant_id', 'primary', 'capacity', 'basin', 'state']]

    # read in dataset of hydro plants from ANEEL
    aneel_plant = get_installed_cap_per_plant_aneel(base_year=year, current=True)[
        ['plant_name', 'type', 'plant_id', 'fuel_type', 'primary', 'capacity', 'basin', 'state']]
    # change the value of 'type' (plant type) based on the classification of 'type' defined in EPE
    # i.e., refine thermal in column 'type' to fossil_thermal and biomass_thermal based on the column 'fuel_type'
    aneel_plant.loc[aneel_plant['fuel_type'] == 'Fossil', 'type'] = 'fossil_thermal'
    aneel_plant.loc[aneel_plant['fuel_type'] == 'Biomass', 'type'] = 'biomass_thermal'

    # check whether duplicated rows exist
    if not epe_plant[epe_plant.duplicated()].empty:
        assert 'EPE dataset contains duplicated plant_id'
    elif not aneel_plant[aneel_plant.duplicated()].empty:
        assert 'ANEEL dataset contains duplicated plant_id'

    # include all items (based on plant_id) from both DataFrames
    # make the format of plant_id (CEG) the same between ANEEL-SIGA and EPE Webmap dataset
    epe_plant['plant_id'] = epe_plant['plant_id'].apply(lambda x: x[:-3] if pd.notna(x) else np.nan)
    total = pd.merge(aneel_plant, epe_plant, on='plant_id', how='outer', indicator=True
                     ).sort_values(by=['type_x', 'type_y'])

    # include plant_id that both DataFrames share
    matched = total[total['_merge'].isin(['both'])].copy()
    # check whether the capacities are matched for EPE and ANEEL (observation: only several doesn't match)
    matched['matched_cap'] = matched.apply(lambda x: x.capacity_x == x.capacity_y, axis=1)
    # check whether the federal state are matched for EPE and ANEEL (observation: only several doesn't match)
    matched['matched_state'] = matched.apply(lambda x: str(x.state_x) in str(x.state_y), axis=1)
    # check whether the plant_name are matched for EPE and ANEEL (observation: only several doesn't match)
    matched['matched_plant_name'] = matched.apply(lambda x: str(x.plant_name_x) in str(x.plant_name_y), axis=1)

    # include plant_id which are not common between two DataFrames
    # to avoid SettingWithCopyWarning: set .copy()
    unmatched = total[~total['_merge'].isin(['both'])].copy()
    unmatched['_merge'] = unmatched['_merge'].apply(lambda x: 'ANEEL_only' if x == 'left_only' else 'EPE_only')
    return matched, unmatched


# %% report

def main_generate_report(year):
    create_folder('results')
    with pd.ExcelWriter(f'results/installed_capacity_comparison_base_year{year}.xlsx', engine='openpyxl') as writer:
        # compare plant number between ONS_gen, ONS_cap, ANEEL, and EPE
        compare_plant_number_epe_aneel_ons_cap(year).to_excel(writer,
                                                              sheet_name='plant_nr_all')

        # difference of installed capacity between ONS_cap and ANEEL
        compare_cap_ons_aneel_epe_per_type(year).to_excel(writer,
                                                          sheet_name='per_type_ons_cap_aneel')
        compare_cap_ons_aneel_epe_per_type_region(year).to_excel(writer,
                                                                 sheet_name='per_region_ons_cap_aneel')

        # difference of installed capacity between EPE and ANEEL
        # match each power plants and sum the results by states
        compare_epe_aneel_cap_per_type_state(year).groupby(level=0).sum().to_excel(writer,
                                                                                   sheet_name='per_type_epe_aneel')
        compare_epe_aneel_cap_per_type_state(year).to_excel(writer,
                                                            sheet_name='per_state_epe_aneel')
        plant_id_matched_aneel_epe, plant_id_unmatched_aneel_epe = match_epe_aneel_cap_per_plant(year)
        plant_id_matched_aneel_epe.to_excel(writer, sheet_name='id_matched_aneel_epe')
        plant_id_unmatched_aneel_epe.to_excel(writer, sheet_name='id_unmatched_aneel_epe')


# %% test

def read_ref_gen_ons_per_plant(base_year, subdivision=False):
    """
    TODO: category data https://www.dataquest.io/blog/pandas-big-data/
    source: PerformanceWarning-https://github.com/pandas-dev/pandas/issues/3622
    read in reference data of ONS power generation: hourly, by each plant, by plant type
    @param subdivision: bool, True, the default plant type is to further subdivided
                        - default type: 'on_wind', 'hydro','solar_pv','nuclear','thermal'
                        - subdivided type: see dict, type_subdivision
    @return:
    @note: the output contains NaN values in column plant_id
           the region information might not be consistent in the ONS dataset with ANEEL-SIGA and EPE Webmap dataset
    """
    try:
        per_plant = pd.read_csv(f'resource/ONS_historical_generation_{base_year}.csv')
    except FileNotFoundError:
        # get data file names
        files = glob.glob(f'raw/*_{str(base_year)}_*_Simples_Geração_de_Energia_Dia_Full_Data_data.csv')

        # red in the file
        datasets = []
        for fn in files:
            dtypes = {
                'dsc_estado': 'category',
                'id_subsistema': 'category',
                'nom_tipocombustivel2': 'category',
                'nom_usina2': 'category',
                'Codigo Aneel': 'category',
                'Val Geraenergiaconmwmed': 'float32',
            }
            df = pd.read_csv(fn,
                             sep=';',
                             decimal=',',
                             usecols=[1, 2, 4, 5, 6, 20, 22, 28], index_col=6,
                             dtype=dtypes,  # set dtype to avoid DtypeWarning
                             engine='c',
                             low_memory=True)
            # to avoid ValueError: time data '09.02.2020 03:00:00' does not match format '%d.%m.%y %H:%M:%S' (match)
            # %y used for 2-digit, while %Y for 4-digit year
            df.index = pd.to_datetime(df.index, format='%d.%m.%Y %H:%M:%S')
            datasets.append(df)

        # combine the all datasets into one DataFrame, drop duplicated records and stored to hdf5 format
        per_plant = pd.concat(datasets, axis=0).reset_index().drop_duplicates()

        # translate the PT words into EN
        per_plant = translate_pt_to_en_df(per_plant, 'column_ons_gen')
        # remove the  leading and trailing white space in plant_name
        per_plant['plant_name'] = per_plant['plant_name'].str.strip()
        # select data based on the given year
        per_plant = per_plant[per_plant['time'].dt.year == int(base_year)]

        # complement the time index for the given year(there might be missing time steps) -> not good ideal since the nan value will be filled with 0, and in the dataset there are 0
        # # "merged" has missing values, and a direct pivot_table will lose the whole column.
        # # To keep the "merged" shape, first replace nan with "empty", then replace "empty" with nan
        # per_plant = per_plant.fillna('empty')
        # per_plant = per_plant.pivot_table(index='time',
        #                                   values='capacity',
        #                                   columns=per_plant.columns.drop(['time', 'capacity']).to_list()
        #                                   ).reindex(hourly_timestamp_for_given_year(base_year)
        #                                             )
        # per_plant = per_plant.melt(ignore_index=False).reset_index().rename(columns={'value': 'capacity',
        #                                                                              'index': 'time'})
        # per_plant = per_plant.replace('empty', np.nan)
        # to avoid PerformanceWarning: set format='table'

        if subdivision:
            type_subdivision = {'biomass_thermal': ['Biomass', 'Industrial waste'],
                                'gas_thermal': ['Gas', 'Natural gas'],
                                'oil_thermal': ['Diesel oil', 'Petroleum', 'Fuel oil'],
                                'coal_thermal': ['Coal'],
                                'nuclear': ['Nuclear'],
                                'solar_pv': ['Photovoltaic'],
                                'on_wind': ['Wind'],
                                'hydro': ['Hydraulic']
                                }
            for subdivision_type, fuel_primary in type_subdivision.items():
                per_plant.loc[per_plant['primary'].isin(fuel_primary), 'type'] = subdivision_type
        per_plant.to_csv(f'resource/ONS_historical_generation_{base_year}.csv')
    return per_plant  # MWh


def get_plant_id_ons_gen(base_year):
    ons_gen = read_ref_gen_ons_per_plant(base_year)[
        ['type', 'plant_name', 'plant_id', 'state', 'region', 'primary']]
    ons_gen_plant = ons_gen.drop_duplicates().sort_values(by='plant_id')
    # plant_id of ANEEL and EPE is different. EPE has '.01' (one plant '.02') in the end, while ANEEL doesn't
    # delete the last three characters from ons_gen; same option in def get_epe_per_plant_installed_cap()
    ons_gen_plant['plant_id'] = ons_gen_plant['plant_id'].apply(lambda x: x[:-3] if pd.notna(x) else np.nan)
    # get the information of belonging state of the power plants from 'plant_id'
    ons_gen_plant = get_state_from_plant_id(ons_gen_plant)
    return ons_gen_plant


def match_plant_name_ons_cap_ons_gen(base_year):
    # read installed capacity from ONS for each plant
    ons_plant = read_ons_cap(base_year)
    ons_gen_plant = get_plant_id_ons_gen(2020)

    # make the plant name in a similar string format
    ons_plant['plant_name'] = delete_accents_pt_words_in_series(ons_plant['plant_name']).apply(lambda x: x.upper())
    ons_gen_plant['plant_name'] = delete_accents_pt_words_in_series(ons_gen_plant['plant_name']).apply(
        lambda x: x.upper())
    total = pd.merge(ons_plant, ons_gen_plant, on='plant_name', how='outer', indicator=True).sort_values(by='_merge')
    matched = total[total['_merge'] == 'both']
    unmatched = total[~total.isin(matched)].dropna(how='all')
    unmatched['_merge'] = unmatched['_merge'].apply(lambda x: 'ONS_cap_only' if x == 'left_only' else 'ONS_gen_only')
    return matched, unmatched


def get_ons_installed_capacity():
    """
    ONS Historical Database
    data and metadata: https://dados.ons.org.br/dataset/capacidade-geracao
    access date: 2022 12 08
    """

    ons = translate_pt_to_en_df(pd.read_csv('raw/raw_CAPACIDADE_GERACAO.csv', sep=';'), 'column_ons')
    # drop the columns as they are duplicated info after translation
    ons = ons.drop(['region_id', 'state_name'], axis=1)
    return ons


from functools import reduce


def harmonise_plant_id(df):
    """Revise the format of CEG in dataset for harmonisation
    Notes:
        - reason: EPE Webmap and ONS installed capacity dataset has different format of CEG regarding the last three
                  element; ANEEL don't have the version number
        - explanation: The last three element is the version number
        - revise the CEG will not lead to the change number of unique CEG

                                 ANEEL-SIGA          EPE Webmap       ONS Historical Database (installed capacity)
    data entities                  10541               3178                4191
    unique CEG                     10541               3160                1389
    unique CEG (after revision)    10541               3160                1389

    """
    df['plant_id'] = df['plant_id'].apply(lambda x: x[:-3] if pd.notna(x) else np.nan)
    return df


# ONS Historical Database (installed capacity) -> operation
ons = harmonise_plant_id(get_ons_installed_capacity())
ons.to_csv('resource/ONS_installed_capacity_operation_full.csv')
# EPE Webmap (installed capacity) -> operation and planned
epe = harmonise_plant_id(read_shp_power_plants_from_epe())
epe.to_csv('resource/EPE_Webmap_installed_capacity_operation_and_planned_full.csv')
# ANEEL-SIGA (installed capacity) -> operation and planed
aneel = read_aneel_raw()
epe.to_csv('resource/ANEEL_SIGA_installed_capacity_operation_and_planned_full.csv')


# if '__name__' == '__main__':
base_year = 2018
main_generate_report(base_year)
# difference of plant name between ONS_cap and ONS_gen_max
# plant_nm_matched, plant_nm_unmatched = match_plant_name_ons_cap_ons_gen(2018)
