
import re
import mermaid as md
from loguru import logger
from glob import glob
import json
import numpy as np
import os
import ee

from .gee.mcp.server import genai

UNIT_PROMPT = "- For numerical answers with units, use SI and SI-derived units, specifically km^2 for area, metric tonnes for mass. In final printouts indicate the units"


# removes leading spaces of each line in a string
remove_leading_spaces = lambda t: '\n'.join([l.strip() for l in t.splitlines()])

def modify_variable(code, var_name, new_value):
    """Deterministic variable substitution in generated GEE Python code.

    Replaces the first assignment of `var_name` with `new_value`, without
    requiring an LLM call.

    :param code: the Python source code string
    :param var_name: name of the variable to modify
    :param new_value: the new value to assign (will be repr'd if not already a string)
    :returns: the modified code string
    :raises ValueError: if the variable is not found in the code
    """
    pattern = rf'^(\s*{re.escape(var_name)}\s*=\s*)(.+)$'
    modified = re.sub(pattern, rf'\g<1>{repr(new_value)}', code, count=1, flags=re.MULTILINE)
    if modified == code:
        raise ValueError(f"variable '{var_name}' not found in code")
    return modified


def extract_xml_tag(text, tag):
    p1 = text.find(f'<{tag}>')
    p2 = text.find(f'</{tag}>')

    if p2<=p1:
        raise ValueError(f'no tag <{tag}> in genai response')

    return text[p1+len(tag)+2:p2]

def extract_tag(text, tag):
    # extract the graph
    pattern = r'```{tag}(.*)```'.format(tag=tag) 
    match = re.search(pattern, text, flags=re.DOTALL)
    if match:
        # extract the graph definition
        content = match.group(1)
    
        return content

    else:
        raise ValueError(f'no {tag} found in genai response')
    

class SanityCheck:

    def __init__(self, genai, dataset_dir, question_id, require_javascript = False):
        self.genai = genai
        self.dataset_dir = dataset_dir
        self.question_id = question_id

        file = f'{dataset_dir}/{question_id}.json'

        if not os.path.exists(file):
            raise ValueError(f'question {question_id} not found in {dataset_dir}')

        with open(file) as f:
            self.data = json.load(f)


        self.question = self.data['question']

        if 'graph_fixed' in self.data.keys():
            self.graph = self.data['graph_fixed']
            logger.info('loaded graph fixed')
        elif 'graph' in self.data.keys():
            self.graph = self.data['graph']
            logger.info('loaded graph')
        else:
            raise ValueError('no graph found in question record')

        if require_javascript:
            if 'javascript_fixed' in self.data.keys():
                self.javascript = self.data['javascript_fixed']
                logger.info('loaded javascript fixed')
            elif 'javascript' in self.data.keys():
                self.javascript = self.data['javascript']
                logger.info('loaded javascript')
            else:
                raise ValueError('no graph found in question record')
        else:
            logger.info('no javascript loaded')


    def extract_datasets_locations_and_periods(self, verbose=True):
        prompt = f"""
        you are an expert data scientist specialized in earth observation datasets and, specifically, in Google
        Earth Engine datasets and algorithms.
        
        **The context**
        
        We have the following question that we want to solve with Google Earth Engine
        
        <QUESTION>
        {self.question}
        </QUESTION>
        
        and the following graph specifying the flow of operations with Google Earth Engine datasets to build a response to it.
        
        <GRAPH>
        {self.graph}
        </GRAPH>
        
        **You task**
        
        Provide a list of the Google Earth Engine datasets required to answer the question, together with the time periods and
        coordinates of the geographical areas of interest (AOIs) required for each dataset. 
        
        Your output must be a list of json strings with fields 'dataset', 'date_periods', 'aois' where
        
        - 'dataset' is a string with the Google Earth Engine dataset anem
        - 'date_periods' is a list of dictionaries with keys 'from' and 'to'
        - 'aois' is a list of dicttionaries with keys 'north-west' and 'south-east' each one with a pair (longitude, latitude)
          representing the coordinates of the aoi bounding box
        
        Note that a dataset might be required more than once, each time possibly in different locations and time periods
        
        **Example output**
        
        [ 
          {{
           'dataset': 'ESA/WorldCover/v200/2021',
           'date_periods': [ {{'from': '2023-10-01', 'to': '2023-12-31'}},
                             {{'from: '204-03-10', 'to': '2024-05-01' }} ],
           'aois': [ {{'north-west': (5,40.3), 'south-east': (4.5, 41.7)}}]
        
          }}
        ]
        
        
        """

        if verbose: logger.info('calling genai for extraction')
        
        r = self.genai.call(prompt)
        r['json'] = eval(extract_tag(r['answer'], 'json'))
        
        if verbose and 'thought' in r.keys(): logger.info(r['thought'])
        
        return r
