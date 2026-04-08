FROM public.ecr.aws/lambda/python:3.12

# Copy requirements and install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy project code
COPY . ${LAMBDA_TASK_ROOT}

# Lambda handler entrypoint
CMD ["lambda_handler.handler"]
