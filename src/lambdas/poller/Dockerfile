FROM public.ecr.aws/lambda/python:3.14

RUN dnf install -y tar gzip \
    && curl -fsSL https://antigravity.google/cli/install.sh | bash \
    && mv /root/.local/bin/agy /usr/local/bin/agy \
    && chmod 755 /usr/local/bin/agy \
    && rm -rf /root/.local /root/.cache \
    && dnf clean all

COPY *.py ${LAMBDA_TASK_ROOT}/

CMD ["handler.lambda_handler"]