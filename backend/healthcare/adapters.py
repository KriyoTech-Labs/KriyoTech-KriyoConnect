"""Bounded inbound transports. External writes and clinical interpretation are unsupported."""
import importlib.util
import json
import posixpath
import base64
from urllib.parse import unquote, urlsplit

from django.conf import settings
from django.core.files.base import ContentFile
from rest_framework.exceptions import ValidationError

from erp.security import ERPError, credentials, request as remote_request


def capabilities(connection):
    if connection.adapter in {"REST", "FHIR", "DICOMWEB"}:
        parsed = urlsplit(connection.endpoint)
        return bool(parsed.scheme in {"http", "https"} and parsed.hostname and not parsed.username and not parsed.password and not parsed.fragment)
    if connection.adapter == "SFTP":
        return bool(connection.endpoint and importlib.util.find_spec("paramiko") and
                    getattr(settings, "HEALTHCARE_SFTP_KNOWN_HOSTS", "") and getattr(settings, "HEALTHCARE_SFTP_HOSTS", []))
    return False


def hl7_financial_records(message):
    if not isinstance(message, str) or len(message.encode()) > 2 * 1024 * 1024:
        raise ValidationError("Use an authenticated HL7 financial message up to 2 MB.")
    segments = [line.split("|") for line in message.replace("\n", "\r").split("\r") if line.strip()]
    if not segments or segments[0][0] != "MSH":
        raise ValidationError("An HL7 message header is required.")
    records = [{"FT1": fields} for fields in segments if fields[0] == "FT1"]
    if not 1 <= len(records) <= 500:
        raise ValidationError("Provide between 1 and 500 financial transaction segments. Clinical segments are not imported.")
    return records


def sftp_records(connection, secret):
    if not capabilities(connection):
        raise ValidationError("Configure the optional SFTP library, approved hosts and pinned known-host keys before pulling exports.")
    import paramiko
    parsed = urlsplit(connection.endpoint)
    try:
        port = parsed.port or 22
    except ValueError:
        raise ValidationError("Invalid SFTP port.") from None
    if (parsed.scheme != "sftp" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment
        or f"{parsed.hostname}:{port}" not in settings.HEALTHCARE_SFTP_HOSTS):
        raise ValidationError("The exact SFTP host and port must be approved in server configuration. Embed no credentials in the endpoint.")
    path = posixpath.normpath(unquote(parsed.path))
    prefixes = getattr(settings, "HEALTHCARE_SFTP_PATH_PREFIXES", ["/exports/healthcare/"])
    if not any(path.startswith(prefix.rstrip("/") + "/") for prefix in prefixes) or not path.lower().endswith((".csv", ".xlsx")):
        raise ValidationError("Choose an approved financial CSV/XLSX export path.")
    client = paramiko.SSHClient()
    try:
        client.load_host_keys(settings.HEALTHCARE_SFTP_KNOWN_HOSTS)
        client.set_missing_host_key_policy(paramiko.RejectPolicy())
        client.connect(parsed.hostname, port=port, username=secret.get("username"), password=secret.get("password"),
                       timeout=20, auth_timeout=20, banner_timeout=20, look_for_keys=False, allow_agent=False)
        with client.open_sftp() as source:
            canonical = source.normalize(path)
            if not any(canonical.startswith(prefix.rstrip("/") + "/") for prefix in prefixes):
                raise ValidationError("The resolved remote path is outside approved exports.")
            with source.open(canonical, "rb") as handle:
                content = handle.read(2 * 1024 * 1024 + 1)
        from .revenue import parsed_file
        return parsed_file(ContentFile(content, name=path.rsplit("/", 1)[-1]))
    except ValidationError:
        raise
    except Exception:
        raise ValidationError("SFTP retrieval failed. Verify the approved host, pinned key, read-only credentials and export path.") from None
    finally:
        client.close()


def pull(connection):
    try:
        secret = credentials(connection)
        if connection.adapter == "SFTP":
            return sftp_records(connection, secret)
        if connection.adapter not in {"REST", "FHIR", "DICOMWEB"} or not connection.endpoint:
            raise ValidationError("Use an authenticated staged export for this inbound adapter.")
        headers = {"Accept": "application/fhir+json" if connection.adapter == "FHIR" else "application/dicom+json" if connection.adapter == "DICOMWEB" else "application/json"}
        if secret.get("bearer_token"):
            headers["Authorization"] = "Bearer " + secret["bearer_token"]
        elif secret.get("username") and secret.get("password"):
            encoded = base64.b64encode(f"{secret['username']}:{secret['password']}".encode()).decode()
            headers["Authorization"] = "Basic " + encoded
        if connection.adapter == "DICOMWEB":
            payload = json.loads(remote_request(connection.endpoint, headers=headers, xml=True))
            if not isinstance(payload, list):
                raise ValidationError("DICOMweb metadata export must be a JSON array; imaging binaries are not imported.")
            return payload
        payload = remote_request(connection.endpoint, headers=headers)
        if connection.adapter == "FHIR":
            if payload.get("resourceType") != "Bundle":
                raise ValidationError("The read-only FHIR endpoint must return a JSON Bundle.")
            return [entry.get("resource", {}) for entry in payload.get("entry", [])]
        from .integration_api import path_value
        return path_value(payload, connection.records_path or "records")
    except ERPError as error:
        raise ValidationError(str(error)) from None
    except (ValueError, TypeError):
        raise ValidationError("The source returned invalid bounded metadata.") from None
