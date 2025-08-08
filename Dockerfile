FROM python:3.12-slim

RUN mkdir /source_code

WORKDIR /source_code

COPY ./requirements.txt /source_code/requirements.txt

RUN /usr/local/bin/python -m pip install --upgrade pip

RUN pip install --no-cache-dir --upgrade -r requirements.txt

COPY . /source_code

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]