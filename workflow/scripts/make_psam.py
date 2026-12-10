# Script: generate_sample_psam.py
import pandas as pd
import sys
import logging
from pathlib import Path

# array_sheet sits beside this script, and Snakemake appends this folder to the
# module search path when it runs the script. Import it without writing a
# __pycache__ folder into workflow/, which consumers list as a DVC dependency.
sys.dont_write_bytecode = True
from array_sheet import plink_id

logging.basicConfig(filename=snakemake.log[0], level=logging.DEBUG)
logger = logging.getLogger()

# Input files
sample_map_file = snakemake.input.sample_map
apt_report_file = snakemake.input.apt_report
output_psam = snakemake.output.psam
output_map = snakemake.output.id_map

# Load the sample map and AxiomGT1 report files
logger.info("Loading sample_map.txt")
# dtype=str keeps every id as written. The sheet check stops on an id that
# pandas reads as a missing value, such as NA.
sample_map_df = pd.read_csv(sample_map_file, sep='\t', header=None, names=['cel_files','sample_id'], dtype=str)
logger.debug(sample_map_df)

logger.info("Loading AxiomGT1.report.txt")
# The report opens with lines that start with '#'. Only those are skipped: a
# '#' inside a row, such as one in a CEL file name, is part of the value.
with open(apt_report_file) as report:
    header_lines = 0
    for line in report:
        if not line.startswith("#"):
            break
        header_lines += 1
apt_report_df = pd.read_csv(apt_report_file, sep='\t', skiprows=header_lines)
apt_report_df=apt_report_df[['cel_files','computed_gender']]
logger.debug(apt_report_df)

# Join sample map with sex report on CEL file name
logger.info("Merging sample mapping and APT report")
mapped_df = apt_report_df.merge(sample_map_df, on='cel_files', how='left')
# The sheet check makes each CEL file name unique, so the join keeps one row
# per array. A reported array with no id in the map would leave an empty id in
# the PSAM and in id_map.tsv, so stop instead.
unmatched = mapped_df.loc[mapped_df['sample_id'].isna(), 'cel_files']
if len(unmatched) > 0:
    raise ValueError('CEL files in the APT report with no id in the sample map: ' + ', '.join(map(str, unmatched)))
mapped_df['computed_gender'] = mapped_df['computed_gender'].map({'male': 1, 'female': 2}).fillna(0).astype(int)
logger.debug(mapped_df)

logger.info("Adjusting sample names for plink")
id_map_df=mapped_df[['sample_id']].copy()
# plink_id is the function the sheet check uses to stop two ids that would
# become one PLINK id.
id_map_df['plink_sample_id'] = id_map_df['sample_id'].map(plink_id)
logger.debug(id_map_df)
id_map_df.to_csv(output_map, sep='\t', header=False, index=False)

# Create the metadata.psam DataFrame with default values for FID, PAT, MAT, and Provided_Ancestry
logger.info('Creating the metadata.psam DataFrame with default values')
psam_df = pd.DataFrame({
    '#FID': [0] * len(mapped_df),
    'IID': id_map_df['plink_sample_id'],
    'PAT': [0] * len(mapped_df),
    'MAT': [0] * len(mapped_df),
    'SEX': mapped_df['computed_gender'],
    'Provided_Ancestry': ['NONE'] * len(mapped_df)
})
logger.debug(psam_df)

# Write the PSAM file
logger.info('Writing psam to ' + output_psam)
psam_df.to_csv(output_psam, sep='\t', index=False)
