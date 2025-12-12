"""Custom logging handler for writing logs to Azure Blob Storage."""

import os
import logging
from datetime import datetime
from azure.storage.blob import BlobServiceClient, ContentSettings

class AzureBlobLogHandler(logging.Handler):
    """
    A Python logging handler that sends logs to Azure Blob Storage.
    It buffers logs in memory and uploads them as a single blob on close
    or when the buffer is full.
    """

    def __init__(self, connection_string: str, container_name: str, blob_name_prefix: str = "logs/"):
        super().__init__()
        if not connection_string:
            raise ValueError("Azure Storage connection string is required.")
        if not container_name:
            raise ValueError("Azure Blob Storage container name is required.")

        self.connection_string = connection_string
        self.container_name = container_name
        
        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S_%f")
        self.blob_name = f"{blob_name_prefix}{timestamp}.log"
        
        self.log_buffer = []
        
        try:
            self.blob_service_client = BlobServiceClient.from_connection_string(self.connection_string)
            # Ensure container exists
            try:
                self.blob_service_client.create_container(self.container_name)
            except Exception:
                # Container likely already exists
                pass
        except Exception as e:
            # If connection fails, we can't log to Azure.
            # Log an error to stderr as a last resort.
            print(f"FATAL: Could not connect to Azure Blob Storage. {e}")
            self.blob_service_client = None

    def emit(self, record: logging.LogRecord):
        """Append the formatted log record to the buffer."""
        if self.blob_service_client:
            self.log_buffer.append(self.format(record))

    def flush(self):
        """Upload the buffered logs to Azure Blob Storage."""
        if self.blob_service_client and self.log_buffer:
            log_data = "\n".join(self.log_buffer)
            blob_client = self.blob_service_client.get_blob_client(
                container=self.container_name, blob=self.blob_name
            )
            content_settings = ContentSettings(content_type='text/plain')
            blob_client.upload_blob(log_data.encode('utf-8'), overwrite=True, content_settings=content_settings)
            self.log_buffer = []

    def close(self):
        """Flush any remaining logs and close the handler."""
        self.flush()
        super().close()
