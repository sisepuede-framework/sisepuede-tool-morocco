import numpy as np
import pandas as pd
import sisepuede.comparisons.classes as scc
import sisepuede.core.support_classes as sc
import sisepuede.transformers.strategies as trs
import sisepuede.utilities._toolbox as sf
import warnings
from sisepuede.core.model_attributes import is_model_attributes
from typing import *




##########################
#    GLOBAL VARIABLES    #
##########################

# delimiters
_DELIM_SSP_FIELDS = "|"

# some groupings
_EMISSION_GROUPING_ALL = "All"

# fields
_FIELD_CREDIT_VALUE = "total_value_carbon_credits_mm_usd" # add units management
_FIELD_EMISSION_DIFF = "diff_emission_total_co2e"
_FIELD_EMISSION_GROUPING = "emission_grouping"
_FIELD_PATHWAY_ACHIEVEMENT_EXPECTATION = "pathway_acheivement_expectation"
_FIELD_PRICE_CARBON = "price_mm_usd_carbon_per_mt"
_FIELD_PROPORTIONAL_A6_EXCESS_ALLOC = "proportional_a6_excess_allocation"
_FIELD_SSP_FIELDS = "sisepuede_fields"
_FIELD_VALUE_NDC2 = "target_mt_co2e_ndc2"

# ndc source types
_SOURCE_TARG_INV = "inventory"
_SOURCE_TARG_MOD = "model"

# some units
_UNITS_COST = "mmm_usd"         # temp specification of cost units
_UNITS_MASS_INV_FIXED = "mt"    # units to fix inventory values at
warnings.warn("_UNITS_COST hard coded in ssp_asix. Should read from cost module when available.")



#################
#    CLASSES    #
#################


class EmissionGroupingTarget:
    """Simple class storing emissions grouping targets. Can be from 
        "inventory" or "model".

    Initialization Arguments
    ------------------------
    df_targets : pd.DataFrame
        DataFrame, long by grouping and year, storing targets. Must use 
        time_periods.field_year for the year
    df_emissions_grouping : pd.DataFrame
        DataFrame storing the map of groupings to SSP fields
    model_attributes : ModelAttributes
        ModelAttributes used to store certain information
    target_source : str
        The source of the NDC targets. Can be:
        * "inventory":      target is coming from an inventory. Fixed at units
        * "model":          target is coming from SSP. Dependent on 
                            model_attributes

    Keyword Arguments
    -----------------
    field_emission_grouping : str
        Field in df_emissions_grouping storing the group title
    field_ssp_fields : str
        Field in df_emissions_grouping storing the fields to split on
    """

    def __init__(self,
        df_targets: pd.DataFrame,
        df_emissions_grouping: pd.DataFrame,
        model_attributes: 'ModelAttributes',
        target_souce: str,
        field_emissions_grouping: str = _FIELD_EMISSION_GROUPING,
        field_ssp_fields: str = _FIELD_SSP_FIELDS,
    ) -> None:

        self._initialize_model_attributes(model_attributes, )
        self._initialize_data(
            df_targets,
            df_emissions_grouping,
            target_souce,
            field_emissions_grouping,
            field_ssp_fields,
        )


        return None
        


    def _initialize_data(self,
        df_targets: pd.DataFrame,
        df_emissions_grouping: pd.DataFrame,
        target_source: str,
        field_emissions_grouping: str = _FIELD_EMISSION_GROUPING,
        field_ssp_fields: str = _FIELD_SSP_FIELDS,
    ) -> None:
        """Initialize the ModelAttributes object and associated properties. Sets
            the following properties:

            * self.model_attributes
            * self.time_periods
        """

        ##  CHECK TYPES

        # set fields
        field_target = get_field_emission_target(
            target_source, 
            self.model_attributes, 
        )

        # check emission grouping
        if not isinstance(df_emissions_grouping, pd.DataFrame):
            tp = type(df_emissions_grouping)
            raise TypeError(f"Invalid type '{tp}' of df_emissions_grouping: must be pandas DataFrame.")
        sf.check_fields(df_emissions_grouping, [field_emissions_grouping, field_ssp_fields])
        
        # check targets
        if not isinstance(df_targets, pd.DataFrame):
            tp = type(df_targets)
            raise TypeError(f"Invalid type '{tp}' of df_targets: must be pandas DataFrame.")
        sf.check_fields(df_targets, [self.time_periods.field_year, field_emissions_grouping, field_target])


        ##  SET PROPERTIES
        
        self.df_emissions_grouping = df_emissions_grouping
        self.df_targets = df_targets
        self.field_emissions_grouping = field_emissions_grouping
        self.field_target = field_target
        self.target_source = target_source

        return None


        
    def _initialize_model_attributes(self,
        model_attributes: 'ModelAttributes',
    ) -> None:
        """Initialize the ModelAttributes object and associated properties. Sets
            the following properties:

            * self.model_attributes
            * self.time_periods
        """

        if not is_model_attributes(model_attributes, ):
            tp = type(model_attributes)
            raise TypeError(f"Invalid type '{tp}' of model_attributes: must be ModelAttributes object.")
        
        time_periods = sc.TimePeriods(model_attributes, )


        ##  SET PROPERTIES

        self.model_attributes = model_attributes
        self.time_periods = time_periods

        return None







########################
#    CORE FUNCTIONS    #
########################

def get_a6_ranked_mac_bar_df(
    df_credits: pd.DataFrame,
    df_out_diffs: pd.DataFrame,
    df_map_mac: pd.DataFrame,
    df_map_transformation_tkernel: pd.DataFrame,
    strategy_id_allocation: int,                    # TEMPORARY; THIS NEEDS TO MATCH THE ID USED TO RUN THE TORNADO; RIGHT NOW, THESE ARE NOT CONNECTED BC CLAUDE DOES NOT ACTIVELY RUN A TORNADO.
    model_attributes: 'ModelAttributes',
    time_periods: 'TimePeriods',
    field_emission_grouping: str = _FIELD_EMISSION_GROUPING,
    field_pathway_acheivement_expectation: str = _FIELD_PATHWAY_ACHIEVEMENT_EXPECTATION,
    grouping_all: str = _EMISSION_GROUPING_ALL,
    units_cost: str = _UNITS_COST,
    **kwargs,
) -> pd.DataFrame:
    """For a set of 

    Function Arguments
    ------------------
    df_credits : pd.DataFrame
        DataFrame storing credits; output of get_credit_estimate()
    df_out_diffs : pd.DataFrame
        DataFrame storing emissions and cost deltas; first element of output tuple from 
        get_mac()
    df_map_mac : pd.DataFrame
        DataFrame as result of reshape_df_macs_for_combination()
    df_map_transformation_tkernel : pd.DataFrame
        Mapping of transformations to tkernels
    model_attributes : ModelAttributes
        ModelAttributes object for managing units/vars/times

    Keyword Arguments
    -----------------
    df_pathway_acheivement_expectation : pd.DataFrame
        DataFrame mapping with pathway acheivement expectation fraction by year for candidate 
        pathway vs. NDC MACCs
    units_cost : str
        Units for costs in credits
    """

    ##  INITIALIZATION

    # fields
    field_credit_value = "total_value_carbon_credits_mm_usd"
    field_display_share_all = "proportional_a6_excess_allocation"

    field_mac_agg = "mac_aggregate_usd_per_tonne"
    field_mac_tornado = "mac_tornado_usd_per_tonne"
    field_mac_whirlpool = "mac_whirlpool_usd_per_tonne"
    field_strat_stressed = get_field_key_strategy_stressed(model_attributes, )
    
    field_tkernel_code = f"transformer_kernel_code"
    field_transformation_code = "transformation_code"
    field_transformation_code_a6b = f"{field_transformation_code}_a6b"
    field_transformation_code_alt = "transformation_code_alternative"
    
    # reduce to current strategy
    df_map_mac_for_strategy_stressed = (
        df_map_mac[
            df_map_mac[field_strat_stressed].isin([strategy_id_allocation])
        ]
        .drop(columns = field_strat_stressed, )
    )

    # reduce to current strategy
    df_map_transformation_tkernel_stressed = (
        df_map_transformation_tkernel[
            df_map_transformation_tkernel[field_strat_stressed].isin([strategy_id_allocation])
        ]
        .drop(columns = field_strat_stressed, )
    )



    ##  GET ALLOCATION DFs
    
    (
        df_credit_allocation,
        df_credit_allocation_all,
    ) = get_display_weight_by_subsector(
        df_out_diffs,
        model_attributes,
        **kwargs,
    )
    
    # filter to current stressed strategy, then add in for all
    df_alloc = (
        df_credit_allocation[
            df_credit_allocation[field_strat_stressed].isin([strategy_id_allocation])
        ]
        .reset_index(drop = True, )
        .drop(columns = field_strat_stressed, )
    )
    
    df_alloc_all = (
        df_credit_allocation_all[
            df_credit_allocation_all[field_strat_stressed].isin([strategy_id_allocation])
        ]
        .reset_index(drop = True, )
        .drop(columns = field_strat_stressed, )
    )
    
    df_alloc_all[field_emission_grouping] = grouping_all
    df_alloc = sf._concat_df([df_alloc, df_alloc_all[df_alloc.columns]])
    

    ##  CALCULATE "all" CREDITS

    # aggregate
    df_credits_total = df_credits.copy()
    #df_credits_total["SIGN"] = np.sign(df_credits_total[field_credit_value].to_numpy())
    
    df_credits_total = (
        df_credits_total
        .drop(columns = field_emission_grouping)
        .groupby(
            [
                time_periods.field_year,
            ]
        )
        .sum()
        .reset_index()
    )

    # add "all" grouping and concat
    df_credits_total[field_emission_grouping] = grouping_all
    df_credits_total = sf._concat_df([df_credits, df_credits_total])
    
    
    ##  BUILD OUTPUT DATAFRAME
    
    # (1) start building macc; start buy converting transformation codes to tkernel codes
    df_maccs = (
        pd.merge(
            df_alloc,
            df_map_transformation_tkernel_stressed
            .get(
                [
                    field_transformation_code_alt,
                    field_tkernel_code
                ]
            )
            .rename(
                columns = {
                    field_transformation_code_alt: field_transformation_code,
                }
            ),
            how = "left",
        )
        .drop(columns = [field_transformation_code])
    )

    # (2) add in the MAC map (for ranking)
    df_maccs = (
        pd.merge(
            df_maccs,
            df_map_mac_for_strategy_stressed,
            how = "left",
        )
        .dropna()
        .reset_index(drop = True, )
    )
    df_maccs[time_periods.field_year] = df_maccs[time_periods.field_year].astype(int)

    # (3) add in credits
    df_maccs = (
        pd.merge(
            df_maccs,
            df_credits_total,
            how = "inner",
        )
    )
    
    # (4) update total 
    df_maccs[field_credit_value] = df_maccs[field_credit_value].to_numpy()*df_maccs[field_display_share_all].to_numpy()

    # (5) TEMPORARY--FILTER OUT ROWS WITH +
    print("Filtering rows that have +credit with negative mac; this isn't the exact right approach, but do it for now.")
    inds_drop = (df_maccs[field_credit_value] > 0) & (df_maccs[field_mac_agg] < 0)
    df_maccs = df_maccs[~inds_drop]
    
    
    # (6) split and sort values
    fields_sort = [
        time_periods.field_year,
        field_mac_agg,
        field_credit_value,
    ]
    inds_all = df_maccs[field_emission_grouping].isin([grouping_all])

    # all measures
    df_maccs_all = (
        df_maccs[inds_all]
        .sort_values(by = fields_sort)
        .drop(columns = field_emission_grouping, )
        .reset_index(drop = True, )
    )
    df_maccs_by_subsector = (
        df_maccs[~inds_all]
        .sort_values(by = fields_sort)
        .reset_index(drop = True, )
    )

    
    out = (
        df_maccs_all,
        df_maccs_by_subsector,
    )
    
    return out



def get_credit_estimate(
    df_results: pd.DataFrame,
    df_carbon_price: pd.DataFrame,
    emissions_grouping_target: EmissionGroupingTarget,
    **kwargs,
) -> pd.DataFrame:
    """Combine (1) results from a SSP trajectory, (2) carbon prices by year, 
        (3) emission groupings used in NDC targets, and (3) NDC targets to 
        estimate values of A6 tradeable credits.
    """

    # get emission differences
    df_emissions_diff = get_emissions_from_target_years(
        df_results,
        emissions_grouping_target.df_emissions_grouping,
        emissions_grouping_target.df_targets, 
        emissions_grouping_target.field_target,
        emissions_grouping_target.target_source,
        emissions_grouping_target.model_attributes,
        emissions_grouping_target.time_periods, 
        **kwargs,
    )

    # get estimate of credits
    df_out = get_credit_estimate_from_diff(
        df_emissions_diff,
        df_carbon_price,
        emissions_grouping_target.time_periods,
        **kwargs,
    )

    return df_out



def get_credit_estimate_from_diff(
    df_emissions_diff: pd.DataFrame,
    df_carbon_price: pd.DataFrame, #
    time_periods: 'TimePeriods',
    clip_negative: bool = False,
    field_diff: str = _FIELD_EMISSION_DIFF,
    field_emissions_group: str = _FIELD_EMISSION_GROUPING,
    field_price: str = _FIELD_PRICE_CARBON,
    field_value: str = _FIELD_CREDIT_VALUE,
    **kwargs,
) -> pd.DataFrame:
    """For a given scenario (primary), retrieve emissions for a given year
        and aggregate. Calculates surplus over NDC targets from a given result. 

    NOTE: difference is calculated as RESULT - NDC_TARGET; positive values
        indicate EXCEEDING NDC ambition, while negative values indicate
        MISSING NDC targets.

    Function Arguments
    ------------------
    df_emissions_diff : pd.DataFrame
        DataFrame storing difference in emissions between result and NDC
        targets. Output of get_emissions_from_target_years()
        * DIFF > 0:     Indicates ambition EXCEEDS NDC targets. Tradeable 
                            credits.
        * DIFF ≤ 0:     Indicates ambitation at or below NDC targets. No
                            tradeable credits.
    df_carbon_price : pd.DataFrame
        DataFrame storing carbon prices by grouping and year
    df_ndc_targets : pd.DataFrame
        DataFrame storing NDC targets to compare against
    field_ndc_target : str
        Field in df_ndc_targets storing the targets to compare against
    model_attributes : ModelAttributes
        ModelAttributes object storing variable and subsector management
    time_periods : TimePeriods
        TimePeriods support class for SISEPUEDE for managing time_period/year
        exchange in data.
    
    """

    df_data = pd.merge(
        df_emissions_diff,
        df_carbon_price,
    )  

    # add value
    vec_tradeable = (
        np.clip(df_data[field_diff].to_numpy(), 0, np.inf)
        if clip_negative
        else df_data[field_diff].to_numpy()
    )
    vec_price = df_data[field_price].to_numpy()
    df_data[field_value] = vec_tradeable*vec_price

    # return output of interest
    df_data = (
        df_data
        .get(
            [
                time_periods.field_year,
                field_emissions_group,
                field_value,
            ]
        )
    )

    return df_data



def get_df_for_comparer(
    df_out: pd.DataFrame,
    primary_id: int,
    model_attributes: 'ModelAttributes',
) -> pd.DataFrame:
    """Get DataFrames for 
    """
    # some keys
    key_primary = model_attributes.dim_primary_id
    key_region = model_attributes.dim_region
    keys_drop = [x for x in [key_primary, key_region] if x in df_out.columns]
    
    df_ret = (
        df_out[df_out[key_primary].isin([primary_id])]
        .drop(columns = keys_drop)
        .copy()
        .reset_index(drop = True, )
        .fillna(0)
    )

    return df_ret



def get_display_weight_by_subsector(
    df_out_diffs: pd.DataFrame,
    model_attributes: 'ModelAttributes',
    field_display_share_all: str = _FIELD_PROPORTIONAL_A6_EXCESS_ALLOC,
    field_emission_grouping: str = _FIELD_EMISSION_GROUPING,
    grouping_all: str = _EMISSION_GROUPING_ALL,
    units_cost: str = _UNITS_COST,
    **kwargs,
) -> pd.DataFrame:
    """For a set of 

    Function Arguments
    ------------------
    df_out_diffs : pd.DataFrame
        First element of output tuple from get_mac()
    """

    ##  INITIALIZE FIELDS (move to functions)
    
    # components needed
    suffix_torn = trs._PREFIX_STRAT_CODE_PERT_TORNADO.lower()
    suffix_whir = trs._PREFIX_STRAT_CODE_PERT_WHIRLPOOL.lower()
    units_emission_mass = model_attributes.configuration.get("emissions_mass").lower()

    # fields for deltas
    field_cost_tornado = get_field_diff_cost(units_cost, suffix_torn, )
    field_cost_whirlpool = get_field_diff_cost(units_cost, suffix_whir, )
    field_emit_tornado = get_field_diff_emission(units_emission_mass, suffix_torn, )
    field_emit_whirlpool = get_field_diff_emission(units_emission_mass, suffix_whir, )
    
    # fields for display
    
    # fields for macs
    field_mac_mean = "mac_mean_usd_per_tonne"
    field_mac_tornado = "mac_tornado_usd_per_tonne"
    field_mac_whirlpool = "mac_whirlpool_usd_per_tonne"
    
    # keys and indices
    field_strat_id = get_field_key_strategy_stressed(model_attributes, )
    field_transformation_code = "transformation_code"
    
    
    ##  JOIN DFs
    
    fields_ind = [
        field_strat_id,
        field_emission_grouping,
        field_transformation_code,
    ]


    ##  GET CREDIT ALLOCATION
    
    # get allocation dataframe--this really should come from the 
    df_credit_allocation = (
        df_out_diffs[
            df_out_diffs[field_emit_whirlpool] < 0
        ]
        .get(fields_ind + [field_emit_whirlpool])
        .reset_index(drop = True, )
    )
    
    # set 
    df_credit_allocation[field_display_share_all] = (
        df_credit_allocation[[field_emit_whirlpool]]
        /(
            df_credit_allocation
            .drop(columns = field_transformation_code)
            .groupby([field_strat_id, field_emission_grouping])
            .transform("sum")
        )
    ).get(field_emit_whirlpool)

    # drop emisions
    df_credit_allocation = (
        df_credit_allocation
        .drop(columns = [field_emit_whirlpool], )
    )


    ##  SPLIT BY GROUPING/ALL

    inds_all = df_credit_allocation[field_emission_grouping].isin([grouping_all])
    df_credit_allocation_all = (
        df_credit_allocation[inds_all]
        .copy()
        .drop(columns = [field_emission_grouping])
        .reset_index(drop = True, )
    )
    
    df_credit_allocation = (
        df_credit_allocation[~inds_all].reset_index(drop = True, )
        .reset_index(drop = True, )
    )

    out = (
        df_credit_allocation,
        df_credit_allocation_all,
    )
    
    return out



def get_emissions_from_target_years(
    df_results: pd.DataFrame,
    df_emissions_grouping: pd.DataFrame,
    df_ndc_targets: pd.DataFrame, 
    field_ndc_target: Union[str, None], # _FIELD_VALUE_NDC2
    target_source: str,
    model_attributes: 'ModelAttributes',
    time_periods: 'TimePeriods',
    delim_ssp_fields: str = _DELIM_SSP_FIELDS,
    field_diff: str = _FIELD_EMISSION_DIFF,
    field_emissions_group: str = _FIELD_EMISSION_GROUPING,
    field_ssp_emissions_total: str = "emission_total_co2e", ##  PULL THIS FROM SSP FUNCTION
    field_ssp_fields: str = _FIELD_SSP_FIELDS,
    **kwargs,
) -> pd.DataFrame:
    """For a given scenario (primary), retrieve emissions for a given year
        and aggregate. Calculates surplus over NDC targets from a given result. 

    NOTE: difference is calculated as RESULT - NDC_TARGET; positive values
        indicate EXCEEDING NDC ambition, while negative values indicate
        MISSING NDC targets.

    Function Arguments
    ------------------
    df_results : pd.DataFrame
        DataFrame storing results (for single scenario) from SISEPUEDE
    df_emissions_grouping : pd.DataFrame
        DataFrame storing emissions gruopings. MUST be a subset of emissions
        groups contained in df_ndc_targets.
    df_ndc_targets : pd.DataFrame
        DataFrame storing NDC targets to compare against
    field_ndc_target : str
        Field in df_ndc_targets storing the targets to compare against
    model_attributes : ModelAttributes
        ModelAttributes object storing variable and subsector management
    time_periods : TimePeriods
        TimePeriods support class for SISEPUEDE for managing time_period/year
        exchange in data.
    
    field_target : Union[str, None]
        Field in df_ndc_targets storing emision targets.
        * If None:  defaults to get_field_emission_target()
    """

        
    ##  INITIALIZATION

    # some shortcuts
    field_tp = time_periods.field_time_period
    field_yr = time_periods.field_year
    
    # 
    #    NOTE: ADD A CHECK FUNCTION FOR THE EMISSIONS GROUPING
    #
    
    # convert time periods to years
    yrs = df_ndc_targets[field_yr].to_numpy()
    tps = time_periods.years_to_tps(yrs, )


    ##  FILTER AND COPY

    df_filt = df_results[
        df_results[field_tp].isin(tps, )
    ]
    df_compare = (
        time_periods.tps_to_years(df_filt)
        .get([field_yr])
        .copy()
    )

    
    ##  CALCULATE AGGREGATES

    groups_melt = []
    
    for i, row in df_emissions_grouping.iterrows():

        group = str(row[field_emissions_group])
        fields_to_agg = [
            x for x in str(row[field_ssp_fields]).split(delim_ssp_fields, )
            if x in df_filt.columns
        ] ## THIS NEEDS TO BE A PROPER FUNCTION

        # update group aggregate and add grouping to melt
        df_compare[group] = df_filt[fields_to_agg].sum(axis = 1)
        groups_melt.append(group)

    
    ##  MELT, MERGE IN TARGETS, AND CALCULATE DIFFERENCE

    # melt
    df_compare = df_compare.melt(
        id_vars = [field_yr],
        value_vars = groups_melt,
        value_name = field_ssp_emissions_total,
        var_name = field_emissions_group,
    )

    # merge
    df_compare = pd.merge(
        df_compare, 
        df_ndc_targets,
        how = "inner",
    )

    # difference
    field_ndc_target = (
        get_field_emission_target(target_source, model_attributes, )
        if not isinstance(field_ndc_target, str)
        else field_ndc_target
    )

    vec_diff = df_compare[field_ndc_target] - df_compare[field_ssp_emissions_total]
    df_compare[field_diff] = vec_diff
    
    return df_compare


def get_field_emission_target(
    target_source: str,
    model_attributes: 'ModelAttributes',
) -> str:
    """Get the emission target field to use based on (a) where the target is
        from ("inventory")

    Function Arguments
    ------------------
    target_source : str
        The source of the NDC targets. Can be:
        * "inventory":      target is coming from an inventory. Fixed at units
        * "model":          target is coming from SSP. Dependent on 
                            model_attributes
    """
    # get units
    if target_source == _SOURCE_TARG_INV:
        units = _UNITS_MASS_INV_FIXED.lower()
    elif target_source == _SOURCE_TARG_MOD:
        units = get_emissions_target_unit_from_model_attributes(model_attributes, )
    else:
        raise ValueError(f"Invalid target_source = '{target_source}' specified: must be 'inventory' or 'model'")
    
    # set output field
    out = f"target_{units}_co2e"

    return out



def get_emissions_target_unit_from_model_attributes(
    model_attributes: 'ModelAttributes',
) -> str:
    """Get the emission target field to use based on SSP config
    """
    # get the units
    units = (
        model_attributes
        .configuration
        .dict_config
        .get("emissions_mass")
        .lower()
    )

    return units



def get_field_diff_cost(
    units_cost: str,
    suffix: str,
) -> str:
    """Formulate the cost difference field
    """
    out = f"cost_diff_{units_cost}_{suffix}"
    return out


def get_field_diff_emission(
    units_emission_mass: str,
    suffix: str,
) -> str:
    """Formulate the emission difference field, which is an estimated net effect 
        of the transformation.
    """
    out = f"est_transformation_emission_effect_{units_emission_mass}_co2e_{suffix}"
    return out



def get_field_key_strategy_stressed(
    model_attributes: 'ModelAttributes',
) -> str:
    field_st_stressed = f"{model_attributes.dim_strategy_id}_stressed"
    return field_st_stressed



def get_macc(
    df_cba: pd.DataFrame,
    df_ssp: pd.DataFrame,
    strat_id_base: int,
    attr_prim: pd.DataFrame,
    df_mac_index: pd.DataFrame,
    model_attributes: 'ModelAttributes',
    code_grouping_all: str = _EMISSION_GROUPING_ALL,
    field_emission_grouping: str = _FIELD_EMISSION_GROUPING,
    field_mac_mean: str = "mac_mean_usd_per_tonne",
    field_mac_tornado: str = "mac_tornado_usd_per_tonne",
    field_mac_whirlpool: str = "mac_whirlpool_usd_per_tonne",
    field_transformation_code: str = "transformation_code",
    fill_nas_from_other_experiment: bool = True,
    thresh_minimum_emissions_effect: float = 1e-6,
    units_cost: str = _UNITS_COST,
    val_no_mac: float = np.nan,
    #subsectors: Union[str, List[str]],
) -> pd.DataFrame:
    """Calculate the MACC curve by transformation for given subsectors

    Function Arguments
    ------------------
    df_cba : pd.DataFrame
        DataFrame of output CBA for tornado/whirlpool (loaded from file for now)
    df_ssp : pd.DataFrame
        DataFrame of output SSP for tornado/whirlpool (loaded from file for now)
    strat_id_base : int
        Strategy id used as the base case
    attr_prim : pd.DataFrame
        Primary attribute table for tornado/whirlpool (loaded from file for now)
    df_mac_index : pd.DataFrame
        DataFrame storing the
    model_attributes : ModelAttributes
        ModelAttributes object for management
    subsectors : List[str]
        List of subsector abbreviations to build mac curve for. Option to set to 
        "all" to include for all subsectors.

    fill_nas_from_other_experiment : bool
        Try filling MACC NAs from tornado if in whirlpool (and vis versa?)
        
    thresh_minimum_emissions_effect : float
        Minimum *absolute level* (not error) threshold for an emissions effect to 
        be considered real.
    """

    ##   INITIALIZE FIELDS

    # keys
    key_primary = model_attributes.dim_primary_id
    key_strategy = model_attributes.dim_strategy_id
    
    # get the fields to use for calculation
    dict_subsec_to_cb_fields = get_technical_cost_field_map_by_subsector(df_cba, )

    # TEMPORARY BUILD #
    suffix_torn = trs._PREFIX_STRAT_CODE_PERT_TORNADO.lower()
    suffix_whir = trs._PREFIX_STRAT_CODE_PERT_WHIRLPOOL.lower()
    field_st_stressed = get_field_key_strategy_stressed(model_attributes, )
    field_st_torn = f"{key_strategy}_{suffix_torn}"
    field_st_whir = f"{key_strategy}_{suffix_whir}"

    # get unit-based output fields
    units_emission_mass = model_attributes.configuration.get("emissions_mass").lower()
    field_cost_torn = get_field_diff_cost(units_cost, suffix_torn, )
    field_cost_whir = get_field_diff_cost(units_cost, suffix_whir, )
    field_emit_torn = get_field_diff_emission(units_emission_mass, suffix_torn, )
    field_emit_whir = get_field_diff_emission(units_emission_mass, suffix_whir, )
    
    # fields to compare
    fields_cost_all = sorted(
        sum(
            dict_subsec_to_cb_fields.values(),
            []
        )
    )
    fields_emit_all = model_attributes.get_all_subsector_emission_total_fields()

    
    """
    if isinstance(subsectors, str):
        if subsectors == "all":
            # options for "all" here
            fields_cost = sorted(
                sum(
                    dict_subsec_to_cb_fields.values(),
                    []
                )
            )
            fields_emit = model_attributes.get_all_subsector_emission_total_fields()

        else:
            fields_cost = dict_subsec_to_cb_fields.get(subsectors, )
            fields_emit = model_attributes.get_subsector_emission_total_field(subsectors, )

    else if sf.islistlike(subsectors, ):
        for subsec in subsectors:
            fields_cost += dict_subsec_to_cb_fields.get(subsec, )
            fields_emit += [model_attributes.get_subsector_emission_total_field(subsec, )]
    else:
        tp = str(type(subsectors))
        raise TypeError(f"Invalid type '{tp}' for subsectors: must be iterable of strings or string.")
    """

    ##  FORMAT SOME BASELINE DATA

    # base primary id
    prim_base = int(
        attr_prim[
            attr_prim[key_strategy].isin([strat_id_base])
        ]
        .get(key_primary)
        .iloc[0]
    )

    # format the CBA data
    df_cba_prim = (
        pd.merge(
            df_cba,
            attr_prim.get([key_strategy, key_primary]),
            how = "left",
        )
        .drop(columns = [key_strategy])
    )

    # get base DFs (for tornado)
    prim_temp = df_cba_prim[key_primary].unique()[0]
    df_cb_base = get_df_for_comparer(df_cba_prim, prim_temp, model_attributes, ).copy()
    
    for k in df_cb_base:
        # update primary
        if k == key_primary:
            df_cb_base[k] = prim_base
            continue

        # any other dims, ignore
        if k in model_attributes.sort_ordered_dimensions_of_analysis: continue
            
        # all costs are set to 0
        df_cb_base[k] = 0
        
    df_emit_base = get_df_for_comparer(df_ssp, prim_base, model_attributes, )

    # and build comparers for base (don't need to do each iteration)
    comparer_cb_base = scc.DFComparer(df_cb_base, model_attributes, )
    comparer_emit_base = scc.DFComparer(df_emit_base, model_attributes, )


    
    ##  ITERATE OVER EACH TORN/WHIR GROUPING

    # get grouped df and initialize output
    df_mac_grouped = df_mac_index.groupby(key_strategy)
    df_out_diffs = []
    df_out_transformation_macs = []

    
    # iterate over the groupings
    for id_strat, df_mac_ind_cur in df_mac_grouped:

        # current whirlpool primary id
        prim_whir = int(
            attr_prim[
                attr_prim[key_strategy].isin([id_strat])
            ]
            .get(key_primary)
            .iloc[0]
        )
    
        # get DataFrames 
        df_cb_whir = get_df_for_comparer(df_cba_prim, prim_whir, model_attributes, )
        df_emit_whir = get_df_for_comparer(df_ssp, prim_whir, model_attributes, )
        
        # get comparers
        comparer_cb_whir = scc.DFComparer(df_cb_whir, model_attributes, )
        comparer_emit_whir = scc.DFComparer(df_emit_whir, model_attributes, )

        
        # iterate over the current mac
        for i, row in df_mac_ind_cur.iterrows():

            transformation_code = str(row[field_transformation_code])
            strat_stressed = int(row[key_strategy])
            strat_torn = int(row[field_st_torn])
            strat_whir = int(row[field_st_whir])
    
            # get primaries
            prim_torn_cur = int(
                attr_prim[
                    attr_prim[key_strategy].isin([strat_torn])
                ]
                .get(key_primary)
                .iloc[0]
            )
            prim_whir_cur = int(
                attr_prim[
                    attr_prim[key_strategy].isin([strat_whir])
                ]
                .get(key_primary)
                .iloc[0]
            )
    
            # get current values
            df_cba_torn_cur = get_df_for_comparer(df_cba_prim, prim_torn_cur, model_attributes, )
            df_cba_whir_cur = get_df_for_comparer(df_cba_prim, prim_whir_cur, model_attributes, )
            df_emit_torn_cur = get_df_for_comparer(df_ssp, prim_torn_cur, model_attributes, )
            df_emit_whir_cur = get_df_for_comparer(df_ssp, prim_whir_cur, model_attributes, )
    
    
            ##  GET COSTS 

            # SOME NOTES ON SIGNAGE IN COST
            #
            # tornados should be C_WITH - C_BASE = -x - 0 = -x --> where, if -x is < 0, the COST is x
            # with sign = -1, whirlpools should be C_FULL - C_FULL_MINUS = -x - (-x - -x2) = -x2 
            #     (where 0 < x2 < x and x2 is the est. marginal cost of implementing the 
            #     transformation) and 
            #
            
            # costs in tornado -- -cost - 0
            df_cba_torn_all_comp, _ = comparer_cb_base.get_diff(
                df_cba_torn_cur,
                fields_cost_all,
                base_index_in_model_attributes = True,
            )
            
            # costs in whirlpool
            df_cba_whir_all_comp, _ = comparer_cb_whir.get_diff(
                df_cba_whir_cur,
                fields_cost_all,
                base_index_in_model_attributes = True,
                sign = -1,
            )
            
            # emissions in tornado-- emissions fut - emissions base (should be lower, should be negative)
            df_emit_torn_all_comp, _ = comparer_emit_base.get_diff(
                df_emit_torn_cur,
                fields_emit_all,
                base_index_in_model_attributes = True,
            )
            
            # emissions in whirlpool--using sign = -1 means that we will estimate FULL_STRAT - FULL_STRAT_WITHOUT_TRANSFORMATION, so < 0 => reduction from transformation
            df_emit_whir_all_comp, _ = comparer_emit_whir.get_diff(
                df_emit_whir_cur,
                fields_emit_all,
                base_index_in_model_attributes = True,
                sign = -1,
            )
    
            
            ##  ITERATE OVER SUBSECTOR GROUPINGS

            fields_cost = []
            fields_emit = []

            for subsector in model_attributes.all_subsectors + [code_grouping_all]:

                if subsector != code_grouping_all:

                    subsec_abv = model_attributes.get_subsector_attribute(subsector, "abv_subsector")
                    
                    fields_cost_cur = dict_subsec_to_cb_fields.get(subsec_abv, )
                    field_emit_cur = model_attributes.get_subsector_emission_total_field(subsec_abv, )
                    fields_emit_cur = [field_emit_cur]

                    # check field validity
                    if fields_cost_cur is None: continue
                    if field_emit_cur not in df_ssp.columns: continue
                    
                    fields_cost += fields_cost_cur
                    fields_emit += fields_emit_cur
    
                else:
                    fields_cost_cur = fields_cost
                    fields_emit_cur = fields_emit
    
    
                ##  EXTRACT
    
                # costs/emissions in tornado/whirlpool
                total_cost_torn_cur = df_cba_torn_all_comp[fields_cost_cur].fillna(0).sum(axis = 1, ).sum()
                total_cost_whir_cur = df_cba_whir_all_comp[fields_cost_cur].fillna(0).sum(axis = 1, ).sum()
                total_emit_torn_cur = df_emit_torn_all_comp[fields_emit_cur].fillna(0).sum(axis = 1, ).sum()
                total_emit_whir_cur = df_emit_whir_all_comp[fields_emit_cur].fillna(0).sum(axis = 1, ).sum()

                
                ##  GET THE MAC AND ADD
                msg = f"Hard coded factors for converting costs and emissions included in get_macc(). Fix."
                print(msg)
                warnings.warn(msg)

                # 1000 is million usd/billion usd
                factor_torn = 1000
                factor_whir = 1000  
                
                mac_tornado = (
                    factor_torn*total_cost_torn_cur/total_emit_torn_cur
                    if np.abs(total_emit_torn_cur) > thresh_minimum_emissions_effect
                    else val_no_mac
                )
                mac_whirlpool = (
                    factor_whir*total_cost_whir_cur/total_emit_whir_cur
                    if np.abs(total_emit_whir_cur) > thresh_minimum_emissions_effect
                    else val_no_mac
                )
                mac_mean = (mac_tornado + mac_whirlpool)/2

                
                ##  BUILD OUTPUT

                # transformation based mac
                df_out_transformation_macs.append(
                    [
                        strat_stressed,
                        transformation_code,
                        subsector,
                        mac_tornado,
                        mac_whirlpool,
                        mac_mean
                    ]
                )

                # differences by transformation
                df_out_diffs.append(
                    [
                        strat_stressed,
                        transformation_code,
                        subsector,
                        total_cost_torn_cur,
                        total_cost_whir_cur,
                        total_emit_torn_cur,
                        total_emit_whir_cur,
                    ]
                )



    ##  BUILD FINAL OUTPUT DFS

    # transformation MACs
    df_out_transformation_macs = (
        pd.DataFrame(
            df_out_transformation_macs,
            columns = [
                field_st_stressed,
                field_transformation_code,
                field_emission_grouping,
                field_mac_tornado,
                field_mac_whirlpool,
                field_mac_mean,
            ]
        )
        .sort_values(
            by = [
                field_st_stressed,
                field_emission_grouping,
                field_mac_mean,
            ]
        )
        .reset_index(drop = True, )
    )

    # try filling some NAs
    if fill_nas_from_other_experiment:
        # fill nas
        df_out_transformation_macs[field_mac_tornado] = (
            df_out_transformation_macs[field_mac_tornado]
            .fillna(df_out_transformation_macs[field_mac_whirlpool])
        )
        df_out_transformation_macs[field_mac_whirlpool] = (
            df_out_transformation_macs[field_mac_whirlpool]
            .fillna(df_out_transformation_macs[field_mac_tornado])
        )

        # update mean
        df_out_transformation_macs[field_mac_mean] = (
            df_out_transformation_macs[field_mac_tornado].to_numpy()
            + df_out_transformation_macs[field_mac_whirlpool].to_numpy()
        )/2
        
        
    # raw diffs, which can be aggregataed
    df_out_diffs = (
        pd.DataFrame(
            df_out_diffs,
            columns = [
                field_st_stressed,
                field_transformation_code,
                field_emission_grouping,
                field_cost_torn,
                field_cost_whir,
                field_emit_torn,
                field_emit_whir,
            ]
        )
        .sort_values(
            by = [
                field_st_stressed,
                field_emission_grouping,
            ]
        )
        .reset_index(drop = True, )
    )
    
    # final output tuple
    out = (
        df_out_diffs,
        df_out_transformation_macs,
    )


    return out



def get_map_long_transformation_tkernel(
    df_out_transformation_macs: pd.DataFrame,
    id_strat_ndc: int,
    strategies: 'Strategies',
    flag_missing: str = "NONE",
) -> pd.DataFrame:
    """Get the map of transformations by shared tkernel
    """
    matt = strategies.model_attributes

    field_strat_stressed = get_field_key_strategy_stressed(matt, )
    field_id_base = f"{strategies.transformations.field_attr_code}_{id_strat_ndc}"
    field_id_base_out = f"{strategies.transformations.field_attr_code}_a6b"
    field_id_base_pathway = f"{strategies.transformations.field_attr_code}_alternative"
    df_out = []

    strats_iter = sorted(
        list(
            df_out_transformation_macs
            .dropna()
            .get(field_strat_stressed)
            .unique()
        )
    )
    
    for x in strats_iter:
    
        if x == id_strat_ndc: continue
            
        df_cur, _, field_cur = strategies.build_map_shared_tkernels(
            id_strat_ndc, 
            x,
            flag_missing = flag_missing,
        )

        df_cur = df_cur.rename(columns = {field_cur: field_id_base_pathway})

        # clean some elements
        df_cur[field_strat_stressed] = x
        df_cur[field_id_base] = df_cur[field_id_base].astype(str)
        df_cur[field_id_base_pathway] = df_cur[field_id_base_pathway].astype(str)

        # append
        df_out.append(df_cur)
        
    # build the map
    df_out = (
        sf._concat_df(df_out)
        .rename(
            columns = {
                field_id_base: field_id_base_out
            }
        )
    )

    return df_out



def get_ndc_target_df_from_model_run(
    df_output_ssp: pd.DataFrame,
    df_emissions_grouping: pd.DataFrame,
    time_periods: 'TimePeriods',
    model_attributes: 'ModelAttributes',
    delim: str = _DELIM_SSP_FIELDS,
    field_emission_grouping: str = _FIELD_EMISSION_GROUPING,
    field_emission_targets_melted: Union[str, None] = None,
    field_ssp_fields: str = _FIELD_SSP_FIELDS,
    keep_years: Union[List[int], None] = None,
    melt: bool = True,
    min_year: Union[int, None] = None,
) -> pd.DataFrame:
    """Use a model run to set NDC targets. 

    Function Arguments
    ------------------
    df_output_ssp : pd.DataFrame
        DataFrame storing output from SISEPUEDE
    df_emissions_grouping : pd.DataFrame
        DataFrame storing the emissions groupings to use for comparison (e.g., 
        subsector aggregation)
    time_periods : TimePeriods
        TimePeriods object used for year translation
        
    Keyword Arguments
    -----------------
    delim : str
        Delimiter used in df_emissions_grouping
    field_emission_grouping : str
        Field in df_emissions_grouping storing the group title
    field_emission_targets_melted : str
        Field in output to use to store emissions targets in a melted DataFrame 
        (only used if melt == True).
        * If None:  Defaults to get_field_emission_target("model", model_attributes) 
                    value, which is based on model_attributes configuration
    field_ssp_fields : str
        Field in df_emissions_grouping storing the SSP fields (delimitted by 
        delim)
    keep_years : Union[List[int], None]
        Optional specification of years to filter on. If None, keeps all years
        available in the model run specified in df_output_ssp.
    melt : bool
        Melt into long? 
    min_year : Union[int, None]
        Optional minimum year to include
    """

    field_year = time_periods.field_year

    # set by years
    df_return = sf.get_df_sum_fields_from_grouping_df(
        df_output_ssp,
        df_emissions_grouping,
        field_ssp_fields,
        field_emission_grouping,
        delim = delim,
        fields_index = [time_periods.field_time_period],
    )

    df_return = (
        time_periods.tps_to_years(df_return)
        .drop(columns = time_periods.field_time_period, )
    )


    ##  YEAR FILTERING

    # check if a minimum year is specified
    min_year = (
        -1
        if not sf.isnumber(min_year, integer = True, ) 
        else min_year
    )

    # determine which years are to be kept
    keep_years = (
        sorted(df_return[field_year].unique())
        if not sf.islistlike(keep_years)
        else keep_years
    )
    keep_years = [x for x in keep_years if x >= min_year]

    # filter
    df_return = (
        df_return[
            df_return[field_year].isin(keep_years)
        ]
        .reset_index(drop = True, )
    )

    # it not converting to long, there's nothing else to do
    if not melt:
        return df_return


    ##  CONVERT TO LONG?
    
    # get target emissions field and fields that are to be melted
    field_emission_targets_melted = (
        get_field_emission_target("model", model_attributes, )
        if not isinstance(field_emission_targets_melted, str)
        else field_emission_targets_melted
    )

    fields_melt = [x for x in df_return if x != field_year]
    
    # melt to long and return
    df_return = (
        df_return
        .melt(
            id_vars = [field_year],
            value_vars = fields_melt,
            var_name = field_emission_grouping,
            value_name = field_emission_targets_melted,
        )
    )

    return df_return



def get_technical_cost_field_map_by_subsector(
    df_cba: pd.DataFrame,
) -> Dict[str, List[str]]:
    """Map subsector to technical cost fields. Temporary solution function. Too klugey.
    """ 
    # initialize
    dict_out = {}
    fields_technical = [x for x in df_cba.columns if "technical_cost" in x]
    
    # notify that this needs to be improved
    msg = "get_technical_cost_field_map_by_subsector() Needs a cleaner solution that relies on REGEX."
    print(msg)
    warnings.warn(msg)

    # iterate
    for k in fields_technical:
        key = k.split("_")[1]
        
        if key in dict_out.keys():
            dict_out.get(key).append(k)
        else: 
            dict_out.update({key: [k]})

    return dict_out




def reshape_df_maccs_for_combination(
    df_out_transformation_macs: pd.DataFrame,
    df_pathway_acheivement_expectation: pd.DataFrame,
    df_map_transformation_tkernel: pd.DataFrame,
    id_strat_ndc: int,
    model_attributes: 'ModelAttributes',
    field_emission_grouping: str = _FIELD_EMISSION_GROUPING,
    field_pathway_acheivement_expectation: str = "pathway_acheivement_expectation",
    frac_tornado_in_mac: float = 0.5, 
    prefix_a6_baseline: str = "a6_baseline",
) -> pd.DataFrame:
    """Reshape the df_out_transformation_macs dataframe

    Function Arguments
    ------------------
    df_map_transformation_tkernel : pd.DataFrame
        Map between NDC tranformations and others using shared TransformerKernels. Generated
        using Strategies.build_map_shared_tkernels()
        
    Keyword Arguments
    -----------------
    frac_tornado_in_mac : float
        Fraction of tornado MAC to use in aggregate. The rest comes from whirlpool (weighted
        average)
    """

    # fields
    field_mac_agg = "mac_aggregate_usd_per_tonne"
    field_mac_agg_a6b = f"{prefix_a6_baseline}_{field_mac_agg}"
    field_mac_tornado = "mac_tornado_usd_per_tonne"
    field_mac_tornado_a6b = f"{prefix_a6_baseline}_{field_mac_tornado}"
    field_mac_whirlpool = "mac_whirlpool_usd_per_tonne"
    field_mac_whirlpool_a6b = f"{prefix_a6_baseline}_{field_mac_whirlpool}"
    field_strat_stressed = get_field_key_strategy_stressed(model_attributes, )
    field_tkernel_code = f"transformer_kernel_code"
    field_transformation_code = "transformation_code"
    field_transformation_code_a6b = f"{field_transformation_code}_a6b"
    field_transformation_code_alt = "transformation_code_alternative"


    ######################
    #    START SPLITS    #
    ######################
    
    df_mac_pathways = (
        df_out_transformation_macs
        .get(
            [
                field_strat_stressed,
                field_transformation_code, 
                field_emission_grouping
            ]
        )
        .copy()
    )

    # add aggregate mac based on fraction between torn/whirlpool
    vec_mac_aggregate = (
        frac_tornado_in_mac*df_out_transformation_macs[field_mac_tornado].to_numpy() 
        + (1 - frac_tornado_in_mac)*df_out_transformation_macs[field_mac_whirlpool].to_numpy() 
    )
    df_mac_pathways[field_mac_agg] = vec_mac_aggregate
    

    ##  GET A6 BASELINE (NDC) COMPONENT
    
    inds_ndc = df_mac_pathways[field_strat_stressed].isin([id_strat_ndc])
    df_mac_a6b = (
        df_mac_pathways[inds_ndc]
        .drop(columns = [field_strat_stressed])
        .reset_index(drop = True, )
        .rename(
            columns = {field_mac_agg: field_mac_agg_a6b, }
        )
        .copy()
    )

    # map for all emissions groups/transformers for NDC/A6B
    df_map_a6b = sf.explode_merge(
        df_mac_a6b[[field_emission_grouping]].drop_duplicates(),
        df_map_transformation_tkernel
        .get([field_transformation_code_a6b, field_tkernel_code])
        .rename(columns = {field_transformation_code_a6b: field_transformation_code, })
        .drop_duplicates(),
    )

    # merge in 
    df_mac_a6b = (
        pd.merge(
            df_mac_a6b,
            df_map_a6b,
            how = "outer",
        )
        .drop(columns = field_transformation_code, )
        .rename(columns = {field_mac_agg: field_mac_agg_a6b, })
    )

    
    ##  BUILD MAC PATHWAYS DF; MERGE IN ACHIEVEMENT EXPECTATION 

    df_map_pathways = df_mac_pathways[~inds_ndc][[field_emission_grouping]].drop_duplicates()
    df_map_pathways = sf.explode_merge(
        df_map_pathways,
        df_map_transformation_tkernel
        .get([field_transformation_code_alt, field_tkernel_code])
        .rename(columns = {field_transformation_code_alt: field_transformation_code, })
        .drop_duplicates(),
    )

    # merge in the transformation code/tkernel map
    df_mac_pathways = (
        pd.merge(
            df_mac_pathways[~inds_ndc],
            df_map_pathways,
            how = "outer",
        )
        .drop(columns = field_transformation_code, )
    )

    # merge in a6b data
    df_mac_pathways = (
        pd.merge(
            df_mac_pathways, 
            df_mac_a6b,
            how = "outer"
        )
    )

    # fill misssing A6B vals with pathway
    df_mac_pathways[field_mac_agg_a6b] = df_mac_pathways[field_mac_agg_a6b].fillna(df_mac_pathways[field_mac_agg])


    ##  ADD IN ACHIEVEMENT EXPECTATION
    #
    # this can be based on comparing NDC to observations, including by subsector
    # 

    df_mac_pathways = pd.merge(
        df_mac_pathways,
        df_pathway_acheivement_expectation,
        how = "left",
    )
    # do a fill in the other direction
    df_mac_pathways[field_mac_agg] = df_mac_pathways[field_mac_agg].fillna(df_mac_pathways[field_mac_agg_a6b])
    
    # finaly, update aggregate MAC
    vec_achieve = df_mac_pathways[field_pathway_acheivement_expectation].to_numpy()
    df_mac_pathways[field_mac_agg] = (
        df_mac_pathways[field_mac_agg].to_numpy()*vec_achieve
        + df_mac_pathways[field_mac_agg_a6b].to_numpy()*(1 - vec_achieve)
    )

    # drop unneeded columns and NAs; NAs are associated with MACs that don't apply within an emission grouping
    df_mac_pathways = (
        df_mac_pathways
        .dropna(
            how = "all",
            subset = [field_mac_agg, field_mac_agg_a6b],
        )
        .drop(columns = [field_mac_agg_a6b, field_pathway_acheivement_expectation])
    )

    return df_mac_pathways


