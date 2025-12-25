# --- Stage 1: The Builder ---
# This stage installs dependencies into a virtual environment.
FROM python:3.11-slim AS builder

# Set the working directory
WORKDIR /app

# Create a virtual environment
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Copy and install requirements
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip
RUN pip install --no-cache-dir -r requirements.txt


# --- Stage 2: The Final Image ---
# This stage builds the lean, production-ready image.
FROM python:3.11-slim

# Install libmagic1 (runtime dependency for python-magic)
# This MUST be installed before the app runs
RUN apt-get update && apt-get install -y libmagic1 \
    && rm -rf /var/lib/apt/lists/*

# Create a non-root user for security
RUN groupadd -r appuser && useradd --no-log-init -r -g appuser appuser

# Set the working directory
WORKDIR /app

# Copy the virtual environment from the builder stage
COPY --from=builder /opt/venv /opt/venv

# Copy the application code
COPY main.py .

# Grant ownership to the non-root user
RUN chown -R appuser:appuser /app /opt/venv

# Switch to the non-root user
USER appuser

# Expose the port
EXPOSE 8000

# Set the virtual environment path for the runtime
ENV PATH="/opt/venv/bin:$PATH"

# Define the command to run the application
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
