# Use an official Python runtime as a base image
FROM continuumio/miniconda3:latest

# Set the working directory inside the container
WORKDIR /usr/local/app
# Install the application dependencies from requirements.txt
COPY . ./

RUN conda env update --file environment.yaml --name base
RUN conda clean --all --yes

RUN pip install -e .

# install node.js and npm
COPY --from=node:20 /usr/local/bin/node /usr/local/bin/
COPY --from=node:20 /usr/local/lib/node_modules /usr/local/lib/node_modules

# Re-link npm and npx
RUN ln -s /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm && \
    ln -s /usr/local/lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx

# instal mcp inspector
RUN npm install @modelcontextprotocol/inspector@0.15.0



#RUN apt-get update && apt-get install -y curl

#RUN curl -sL https://deb.nodesource.com | bash - \
#    && apt-get install -y nodejs
    
#RUN curl -sL https://deb.nodesource.com/setup_16.x | sudo -E bash -