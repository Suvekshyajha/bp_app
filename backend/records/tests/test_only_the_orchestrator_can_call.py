"""With a client CA set, only a caller that shows a certificate from it AND the token gets in.

Run for real: a records server with mutual TLS, throw-away certificates, three kinds of caller.
"""

import datetime
import ipaddress
import tempfile
from pathlib import Path

import grpc
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

import records_pb2
import records_pb2_grpc
from common import grpc_server
from servicer import RecordsServicer

TOKEN = "records-token-for-tests"


def _make(name, issuer=None, issuer_key=None, ca=False, san=False):
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now = datetime.datetime.now(datetime.timezone.utc)
    builder = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer.subject if issuer else subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=1))
        .not_valid_after(now + datetime.timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
    )
    if san:
        builder = builder.add_extension(x509.SubjectAlternativeName([
            x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), critical=False)

    return builder.sign(issuer_key or key, hashes.SHA256()), key


def _write(folder: Path, name, cert, key=None):
    (folder / f"{name}.crt").write_bytes(cert.public_bytes(serialization.Encoding.PEM))

    if key is not None:
        (folder / f"{name}.key").write_bytes(key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))

    return folder / f"{name}.crt", folder / f"{name}.key"


@pytest.fixture
def secured():
    folder = Path(tempfile.mkdtemp())
    ca, ca_key = _make("test-ca", ca=True)
    server, server_key = _make("localhost", ca, ca_key, san=True)
    client, client_key = _make("orchestrator", ca, ca_key)
    stranger_ca, stranger_key = _make("other-ca", ca=True)
    stranger, stranger_client_key = _make("stranger", stranger_ca, stranger_key)

    ca_path, _ = _write(folder, "ca", ca)
    server_path, server_key_path = _write(folder, "server", server, server_key)
    client_path, client_key_path = _write(folder, "client", client, client_key)
    stranger_path, stranger_key_path = _write(folder, "stranger", stranger, stranger_client_key)

    return {"ca": ca_path, "server": (server_path, server_key_path), "client": (client_path, client_key_path),
            "stranger": (stranger_path, stranger_key_path)}


async def _serve(files):
    server = grpc.aio.server(interceptors=grpc_server.server_interceptors(TOKEN))
    records_pb2_grpc.add_RecordsServiceServicer_to_server(RecordsServicer(), server)
    port = 0
    credentials = grpc.ssl_server_credentials(
        [(files["server"][1].read_bytes(), files["server"][0].read_bytes())],
        root_certificates=files["ca"].read_bytes(), require_client_auth=True,
    )
    port = server.add_secure_port("127.0.0.1:0", credentials)
    await server.start()

    return server, port


def _channel(files, port, identity):
    cert, key = files[identity] if identity else (None, None)
    credentials = grpc.ssl_channel_credentials(
        root_certificates=files["ca"].read_bytes(),
        private_key=key.read_bytes() if key else None,
        certificate_chain=cert.read_bytes() if cert else None,
    )

    return grpc.aio.secure_channel(f"localhost:{port}", credentials)


async def _health(channel, token=True):
    metadata = (("authorization", f"Bearer {TOKEN}"),) if token else ()

    return await records_pb2_grpc.RecordsServiceStub(channel).Health(
        records_pb2.HealthRequest(), metadata=metadata, timeout=5)


@pytest.mark.asyncio
async def test_the_orchestrators_certificate_and_token_get_in(secured):
    server, port = await _serve(secured)

    async with _channel(secured, port, "client") as channel:
        assert (await _health(channel)).ok

    await server.stop(None)


@pytest.mark.asyncio
@pytest.mark.parametrize("identity,token", [
    (None, True),          # the token alone is not enough: no certificate
    ("stranger", True),    # a certificate from another authority
    ("client", False),     # the certificate alone is not enough: no token
])
async def test_anyone_else_is_refused(secured, identity, token):
    server, port = await _serve(secured)

    async with _channel(secured, port, identity) as channel:
        with pytest.raises(grpc.aio.AioRpcError) as error:
            await _health(channel, token)

    assert error.value.code() in (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.UNAUTHENTICATED)

    await server.stop(None)
