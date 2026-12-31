# The official code of SWE-bench that reads a test log. It needs Linux.
FROM python:3.12-slim
RUN apt-get update -qq \
 && apt-get install -y -qq --no-install-recommends git \
 && pip install -q --no-cache-dir swebench==5.0.2
COPY judge.py /judge.py
ENTRYPOINT ["python", "/judge.py"]
