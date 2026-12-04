# USE MULTI-STAGE BUILD TO GENERATE SISEPUEDE DOCKER IMAGE 
# - https://pythonspeed.com/articles/conda-docker-image-size/
# 1. build conda and environment 
# 2. use `conda-pack` to transfer to Julia image
# - file can be improved with some work
#   - e.g., move to Julia Alpine, but will require more precise installation


##  (1) BUILD CONDA ENVIRONMENT

FROM continuumio/miniconda3 AS build

# see https://jcristharif.com/conda-docker-tips.html for use of this environment variable
ENV PYTHONDONTWRITEBYTECODE=true

# get and create environment from yaml, then drop unnecessary files 
COPY ./environment_docker.yml environment_docker.yml
RUN conda env create -f environment_docker.yml \
    #&& find /opt/conda/ -follow -type f -name '*.pyc' -delete \
    #&& find /opt/conda/ -follow -type f -name '*.js.map' -delete \
    && conda clean -afy

# get conda-pack
RUN conda install -c conda-forge conda-pack

# next, use conda-pack to build virtual environment at /venv 
RUN conda-pack -n ssp_biomass_env -o /tmp/env.tar \
    && mkdir /venv \
    && cd /venv \
    && tar -xf /tmp/env.tar \
    && rm /tmp/env.tar

# unpack it into bin
RUN /venv/bin/conda-unpack


##  (2) COPY TO JULIA BUILD

FROM julia:1.13.0 AS final
COPY --from=build /venv /venv
WORKDIR /sisepuede

# UPDATE AND GET KEY TOOLS
RUN apt-get update \
    && apt-get install -y curl git g++ gcc vim build-essential wget \
    && rm -rf /var/lib/apt/lists/*

# ADD JULIA TO PYTHON
SHELL ["/bin/bash", "-c"]
RUN source /venv/bin/activate \
    && pip install juliacall==0.9.35 \
    && pip install juliapkg==0.1.26 \
    && pip install git+https://github.com/jcsyme/sisepuede.git@7caf432dead09b936eba0ca8bca036339ab4a373 \
    && pip install git+https://github.com/sisepuede-framework/costs_benefits_ssp.git@main \
    && pip install git+https://github.com/sisepuede-framework/sisepuede-tool-morocco.git

RUN git clone "https://github.com/sisepuede-framework/sisepuede-tool-morocco.git"

# import after installation to ensure julia is installed
RUN source /venv/bin/activate \
    && python -c "import sisepuede.manager.sisepuede_file_structure as sfs; \
    import sisepuede.manager.sisepuede_models as sm; \
    file_struct = sfs.SISEPUEDEFileStructure(); \
    models_all = sm.SISEPUEDEModels(file_struct.model_attributes, allow_electricity_run = True, fp_julia = file_struct.dir_jl, fp_nemomod_reference_files = file_struct.dir_ref_nemo, fp_nemomod_temp_sqlite_db = file_struct.fp_sqlite_tmp_nemomod_intermediate, );";


# SETUP CONDA IN BASH AND SET ENTRYPOINT
# - feed a script from host using -c
SHELL ["conda", "run", "-n", "sisepuede", "/bin/bash", "-c"]
#SHELL ["/bin/bash", "source", "-n", "ssp_biomass_env", "/bin/bash", "-c"]
# /venv/bin/activate;

EXPOSE 3838

WORKDIR /sisepuede/sisepuede-tool-morocco

COPY --chmod=755 <<EOF /sisepuede/sisepuede-tool-morocco/entrypoint.sh
#!/bin/sh
source /venv/bin/activate
shiny run -h 0.0.0.0 -p 3838 src/sisepuede_tool/app.py
EOF


#ENTRYPOINT [ "/bin/bash" ]
ENTRYPOINT ["/bin/bash", "entrypoint.sh"]
# "source", "/venv/bin/activate"
#&& source /venv/bin/activate && shiny run -h 0.0.0.0 -p 3838 src/sisepuede_tool/app.py



# Expose the default Shiny port
#EXPOSE 8000

# Run the Shiny app as the entrypoint
#ENTRYPOINT ["shiny", "run", "--host", "0.0.0.0", "--port", "8000", "app.py"]



