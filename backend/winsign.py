"""
Assinatura com certificados instalados no Windows (repositório "Pessoal").

Como funciona (o mesmo caminho que o Adobe usa):
  1. crypt32.dll  → abre o repositório de certificados do usuário ("MY") e lista
                    os certificados que têm chave privada associada.
  2. crypt32.dll  → CryptAcquireCertificatePrivateKey obtém um "handle" (uma
                    referência) para a chave privada. A chave em si NUNCA sai do
                    Windows / token — só pedimos para o Windows assinar.
  3. ncrypt.dll   → NCryptSignHash assina o hash SHA-256 do documento.
                    Se a chave estiver num token/cartão A3, o próprio Windows (ou
                    o driver do token) abre a janela pedindo o PIN.

Usamos ctypes (chamar DLLs do Windows direto do Python), sem dependências extras.
"""
from __future__ import annotations

import ctypes
import hashlib
import sys
from ctypes import wintypes
from datetime import datetime, timezone
from typing import List, Optional

from asn1crypto import x509 as asn1_x509

IS_WINDOWS = sys.platform == "win32"

# ── Constantes da API do Windows ─────────────────────────────────────────────
CERT_STORE_PROV_SYSTEM_W = 10
CERT_SYSTEM_STORE_CURRENT_USER = 1 << 16
CERT_SYSTEM_STORE_LOCAL_MACHINE = 2 << 16
CERT_STORE_READONLY_FLAG = 0x00008000
CERT_STORE_OPEN_EXISTING_FLAG = 0x00004000
CERT_KEY_PROV_INFO_PROP_ID = 2

CRYPT_ACQUIRE_ONLY_NCRYPT_KEY_FLAG = 0x00040000
CERT_NCRYPT_KEY_SPEC = 0xFFFFFFFF
BCRYPT_PAD_PKCS1 = 0x00000002

# Códigos de erro comuns → mensagens amigáveis
_ERRORS = {
    0x80090036: "Operação cancelada pelo usuário",                 # NTE_USER_CANCELLED
    0x8010006B: "PIN incorreto",                                    # SCARD_W_WRONG_CHV
    0x8010006C: "PIN bloqueado — muitas tentativas incorretas",      # SCARD_W_CHV_BLOCKED
    0x8010000C: "Token/cartão não encontrado — conecte o dispositivo",  # SCARD_E_NO_SMARTCARD
    0x80100069: "Token/cartão foi removido",                        # SCARD_W_REMOVED_CARD
    0x8010002E: "Leitor de cartão/token não encontrado",            # SCARD_E_NO_READERS_AVAILABLE
    0x80090016: "Chave privada não encontrada para este certificado",  # NTE_BAD_KEYSET
    0x8009000D: "Chave privada não encontrada para este certificado",  # NTE_NO_KEY
    0x80092004: "Certificado sem chave privada associada",          # CRYPT_E_NOT_FOUND
    0x80090029: "Algoritmo não suportado pelo dispositivo",         # NTE_NOT_SUPPORTED
}


def _err_msg(code: int) -> str:
    code &= 0xFFFFFFFF
    return _ERRORS.get(code, f"Erro do Windows 0x{code:08X}")


class WinCertError(Exception):
    pass


if IS_WINDOWS:
    class CERT_CONTEXT(ctypes.Structure):
        _fields_ = [
            ("dwCertEncodingType", wintypes.DWORD),
            ("pbCertEncoded", ctypes.POINTER(ctypes.c_ubyte)),
            ("cbCertEncoded", wintypes.DWORD),
            ("pCertInfo", ctypes.c_void_p),
            ("hCertStore", ctypes.c_void_p),
        ]

    PCCERT_CONTEXT = ctypes.POINTER(CERT_CONTEXT)

    class BCRYPT_PKCS1_PADDING_INFO(ctypes.Structure):
        _fields_ = [("pszAlgId", wintypes.LPCWSTR)]

    _crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    _ncrypt = ctypes.WinDLL("ncrypt")

    _crypt32.CertOpenStore.restype = ctypes.c_void_p
    _crypt32.CertOpenStore.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p,
                                       wintypes.DWORD, ctypes.c_void_p]
    _crypt32.CertCloseStore.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    _crypt32.CertEnumCertificatesInStore.restype = PCCERT_CONTEXT
    _crypt32.CertEnumCertificatesInStore.argtypes = [ctypes.c_void_p, PCCERT_CONTEXT]
    _crypt32.CertDuplicateCertificateContext.restype = PCCERT_CONTEXT
    _crypt32.CertDuplicateCertificateContext.argtypes = [PCCERT_CONTEXT]
    _crypt32.CertFreeCertificateContext.argtypes = [PCCERT_CONTEXT]
    _crypt32.CertGetCertificateContextProperty.restype = wintypes.BOOL
    _crypt32.CertGetCertificateContextProperty.argtypes = [PCCERT_CONTEXT, wintypes.DWORD,
                                                           ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD)]
    _crypt32.CryptAcquireCertificatePrivateKey.restype = wintypes.BOOL
    _crypt32.CryptAcquireCertificatePrivateKey.argtypes = [
        PCCERT_CONTEXT, wintypes.DWORD, ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.BOOL)]

    _ncrypt.NCryptSignHash.restype = ctypes.c_long
    _ncrypt.NCryptSignHash.argtypes = [ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD,
                                       ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                                       wintypes.DWORD]
    _ncrypt.NCryptFreeObject.argtypes = [ctypes.c_size_t]


def _open_store(name: str, location: int):
    h = _crypt32.CertOpenStore(
        ctypes.c_void_p(CERT_STORE_PROV_SYSTEM_W), 0, None,
        location | CERT_STORE_READONLY_FLAG | CERT_STORE_OPEN_EXISTING_FLAG,
        ctypes.c_wchar_p(name),
    )
    return h or None


def _iter_store(name: str, location: int):
    """Gera (contexto, bytes DER) de cada certificado do repositório."""
    store = _open_store(name, location)
    if not store:
        return
    try:
        ctx = _crypt32.CertEnumCertificatesInStore(store, None)
        while ctx:
            der = ctypes.string_at(ctx.contents.pbCertEncoded, ctx.contents.cbCertEncoded)
            yield ctx, der
            ctx = _crypt32.CertEnumCertificatesInStore(store, ctx)
    finally:
        _crypt32.CertCloseStore(store, 0)


def _has_private_key(ctx) -> bool:
    cb = wintypes.DWORD(0)
    return bool(_crypt32.CertGetCertificateContextProperty(ctx, CERT_KEY_PROV_INFO_PROP_ID, None, ctypes.byref(cb)))


def _cn(name: asn1_x509.Name) -> str:
    try:
        return name.native.get("common_name") or name.human_friendly
    except Exception:
        return name.human_friendly


def _is_signing_cert(cert: asn1_x509.Certificate) -> bool:
    """Aceita certificados de assinatura (digital_signature / non_repudiation)."""
    ku = cert.key_usage_value
    if ku is None:
        return True
    usages = set(ku.native)
    return bool(usages & {"digital_signature", "non_repudiation"})


# ── API pública ──────────────────────────────────────────────────────────────

def list_certificates() -> List[dict]:
    """Lista certificados do repositório Pessoal que têm chave privada."""
    if not IS_WINDOWS:
        return []
    now = datetime.now(timezone.utc)
    out, seen = [], set()
    for ctx, der in _iter_store("MY", CERT_SYSTEM_STORE_CURRENT_USER):
        if not _has_private_key(ctx):
            continue
        try:
            cert = asn1_x509.Certificate.load(der)
        except Exception:
            continue
        if not _is_signing_cert(cert):
            continue
        thumb = hashlib.sha1(der).hexdigest().upper()
        if thumb in seen:
            continue
        seen.add(thumb)
        nb, na = cert.not_valid_before, cert.not_valid_after
        out.append({
            "thumbprint": thumb,
            "subject": _cn(cert.subject),
            "issuer": _cn(cert.issuer),
            "valid_from": nb.strftime("%d/%m/%Y"),
            "valid_to": na.strftime("%d/%m/%Y"),
            "expired": now > na,
            "not_yet_valid": now < nb,
            "key_algo": cert.public_key.algorithm,
            "icp_brasil": "ICP-Brasil" in cert.issuer.human_friendly
                          or "RFB" in _cn(cert.issuer),
        })
    # válidos primeiro; depois por validade mais longa
    out.sort(key=lambda c: (c["expired"], c["not_yet_valid"],
                            -int(datetime.strptime(c["valid_to"], "%d/%m/%Y").timestamp())))
    return out


def _find_context(thumbprint: str):
    """Retorna um contexto DUPLICADO (o chamador deve liberar) + DER."""
    thumbprint = thumbprint.upper()
    for ctx, der in _iter_store("MY", CERT_SYSTEM_STORE_CURRENT_USER):
        if hashlib.sha1(der).hexdigest().upper() == thumbprint:
            return _crypt32.CertDuplicateCertificateContext(ctx), der
    return None, None


def _cache_dir():
    import os
    from pathlib import Path
    base = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "PDFFlow" / "ac_cache"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _parse_cert_bundle(data: bytes) -> List[asn1_x509.Certificate]:
    """Lê .cer/.crt (DER/PEM) ou .p7b (PKCS#7) e devolve os certificados."""
    from asn1crypto import cms, pem
    certs = []
    blobs = [der for _t, _h, der in pem.unarmor(data, multiple=True)] if pem.detect(data) else [data]
    for blob in blobs:
        try:
            ci = cms.ContentInfo.load(blob)
            if ci["content_type"].native == "signed_data":
                for c in ci["content"]["certificates"]:
                    if c.name == "certificate":
                        certs.append(c.chosen)
                continue
        except Exception:
            pass
        try:
            certs.append(asn1_x509.Certificate.load(blob))
        except Exception:
            pass
    return certs


def _aia_fetch(cert: asn1_x509.Certificate) -> List[asn1_x509.Certificate]:
    """Baixa os certificados da AC emissora (campo AIA). Usa cache local."""
    import urllib.request
    urls = []
    for ad in (cert.authority_information_access_value or []):
        if ad["access_method"].native == "ca_issuers":
            loc = ad["access_location"].native
            if isinstance(loc, str) and loc.lower().startswith("http"):
                urls.append(loc)
    found = []
    for url in urls:
        fn = _cache_dir() / (hashlib.sha1(url.encode()).hexdigest() + ".bin")
        try:
            if fn.exists():
                data = fn.read_bytes()
            else:
                with urllib.request.urlopen(url, timeout=6) as r:
                    data = r.read(2_000_000)
                fn.write_bytes(data)
            found += _parse_cert_bundle(data)
        except Exception:
            continue  # sem internet → segue sem a cadeia (assinatura continua válida)
    return found


def _collect_chain(leaf: asn1_x509.Certificate) -> List[asn1_x509.Certificate]:
    """Monta a cadeia (AC intermediárias e raiz): Windows primeiro, depois AIA."""
    pool = {}

    def add(c):
        lst = pool.setdefault(c.subject.dump(), [])
        if not any(x.dump() == c.dump() for x in lst):
            lst.append(c)

    for store in ("CA", "Root"):
        for loc in (CERT_SYSTEM_STORE_CURRENT_USER, CERT_SYSTEM_STORE_LOCAL_MACHINE):
            for _ctx, der in _iter_store(store, loc):
                try:
                    add(asn1_x509.Certificate.load(der))
                except Exception:
                    pass
    chain, cur = [], leaf
    for _ in range(8):  # limite de profundidade
        if cur.self_signed in ("maybe", "yes"):
            break
        if not pool.get(cur.issuer.dump()):
            for c in _aia_fetch(cur):
                add(c)
        candidates = pool.get(cur.issuer.dump(), [])
        aki = cur.authority_key_identifier
        nxt = None
        for c in candidates:
            if aki is None or c.key_identifier == aki:
                nxt = c
                break
        if nxt is None and candidates:
            nxt = candidates[0]
        if nxt is None or any(x.dump() == nxt.dump() for x in chain):
            break
        chain.append(nxt)
        cur = nxt
    return chain


def sign_hash(thumbprint: str, digest: bytes, hash_alg: str = "SHA256") -> bytes:
    """Assina um hash com a chave privada do certificado (RSA PKCS#1 v1.5)."""
    if not IS_WINDOWS:
        raise WinCertError("Disponível apenas no Windows")
    ctx, _der = _find_context(thumbprint)
    if not ctx:
        raise WinCertError("Certificado não encontrado no Windows")
    hkey = ctypes.c_size_t(0)
    spec = wintypes.DWORD(0)
    free = wintypes.BOOL(False)
    try:
        ok = _crypt32.CryptAcquireCertificatePrivateKey(
            ctx, CRYPT_ACQUIRE_ONLY_NCRYPT_KEY_FLAG, None,
            ctypes.byref(hkey), ctypes.byref(spec), ctypes.byref(free))
        if not ok:
            raise WinCertError(_err_msg(ctypes.get_last_error()))
        try:
            pad = BCRYPT_PKCS1_PADDING_INFO(hash_alg)
            hbuf = ctypes.create_string_buffer(digest, len(digest))
            cb = wintypes.DWORD(0)
            st = _ncrypt.NCryptSignHash(hkey.value, ctypes.byref(pad), hbuf, len(digest),
                                        None, 0, ctypes.byref(cb), BCRYPT_PAD_PKCS1)
            if st != 0:
                raise WinCertError(_err_msg(st))
            sig = ctypes.create_string_buffer(cb.value)
            st = _ncrypt.NCryptSignHash(hkey.value, ctypes.byref(pad), hbuf, len(digest),
                                        sig, cb.value, ctypes.byref(cb), BCRYPT_PAD_PKCS1)
            if st != 0:
                raise WinCertError(_err_msg(st))
            return sig.raw[:cb.value]
        finally:
            if free.value and spec.value == CERT_NCRYPT_KEY_SPEC:
                _ncrypt.NCryptFreeObject(hkey.value)
    finally:
        _crypt32.CertFreeCertificateContext(ctx)


def make_pyhanko_signer(thumbprint: str):
    """Cria um Signer do pyHanko que delega a assinatura ao Windows."""
    from pyhanko.sign import signers
    from pyhanko_certvalidator.registry import SimpleCertificateStore
    from asn1crypto import algos

    ctx, der = _find_context(thumbprint)
    if not ctx:
        raise WinCertError("Certificado não encontrado no Windows")
    _crypt32.CertFreeCertificateContext(ctx)

    cert = asn1_x509.Certificate.load(der)
    if cert.public_key.algorithm != "rsa":
        raise WinCertError("Somente certificados RSA são suportados (padrão ICP-Brasil)")
    key_bytes = (cert.public_key.bit_size + 7) // 8
    chain = _collect_chain(cert)

    class WindowsStoreSigner(signers.Signer):
        async def async_sign_raw(self, data: bytes, digest_algorithm: str, dry_run=False) -> bytes:
            if dry_run:
                # só estimativa de tamanho — NÃO toca na chave (evita pedir PIN 2x)
                return bytes(key_bytes)
            algo = digest_algorithm.lower()
            hfun = {"sha256": hashlib.sha256, "sha384": hashlib.sha384, "sha512": hashlib.sha512}[algo]
            return sign_hash(thumbprint, hfun(data).digest(), algo.upper())

    return WindowsStoreSigner(
        signing_cert=cert,
        cert_registry=SimpleCertificateStore.from_certs(chain),  # o próprio cert já entra como signing_cert
        signature_mechanism=algos.SignedDigestAlgorithm({"algorithm": "sha256_rsa"}),
    ), {
        "subject": _cn(cert.subject),
        "issuer": _cn(cert.issuer),
        "valid_to": cert.not_valid_after.strftime("%d/%m/%Y"),
        "expired": datetime.now(timezone.utc) > cert.not_valid_after,
        "chain": [_cn(c.subject) for c in chain],
    }
