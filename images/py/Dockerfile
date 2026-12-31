FROM python:3.13-slim
RUN pip install --no-cache-dir compliance-trestle==5.2.2 data-dict-yaml==0.0.3 \
 && chmod a+rx /usr/local/bin/data-dict && data-dict --version && trestle version
