# Copyright 2026 KMEE
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""Detached CAdES signature under the ICP-Brasil AD-RB signature policy.

Art. 88 of Portaria MTP 671/2021 asks for the AEJ signed with an ICP-Brasil
certificate (qualified signature, Lei 14.063/2020), in the CAdES format, in a
detached ``.p7s``. ICP-Brasil CAdES signatures follow a signature policy
(DOC-ICP-15.03); for the basic reference (AD-RB), table A.2 of its annex and
the policy itself mandate four signed attributes: content-type,
message-digest, signing-certificate-v2 and signature-policy-identifier.
``cryptography`` writes neither of the last two, so the CMS is built here
with ``asn1crypto``, an Odoo requirement.
"""

import hashlib
from datetime import datetime, timezone

from asn1crypto import algos, cms, core, tsp
from asn1crypto import x509 as asn1_x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa

# PA_AD_RB_v2_4, as listed by ITI in http://politicas.icpbrasil.gov.br/
# LPA_CAdES.der (valid from 2025-06-12 to 2037-10-22). The hash is the one
# inside the policy itself, not the one in the LPA (DOC-ICP-15.03, annex,
# note 2).
POLITICA_OID = "2.16.76.1.7.1.1.2.4"
POLITICA_HASH = bytes.fromhex(
    "1F3C904C44C392FEEF447E21FAA7A04E85D9C0153346320F557B7042AF5DCF13"
)
POLITICA_URI = "http://politicas.icpbrasil.gov.br/PA_AD_RB_v2_4.der"

# id-aa-ets-sigPolicyId and id-spq-ets-uri (RFC 5126).
OID_SIG_POLICY_ID = "1.2.840.113549.1.9.16.2.15"
OID_SPURI = "1.2.840.113549.1.9.16.5.1"


class OtherHashAlgAndValue(core.Sequence):
    _fields = [
        ("hash_algorithm", algos.DigestAlgorithm),
        ("hash_value", core.OctetString),
    ]


class SigPolicyQualifierInfo(core.Sequence):
    _fields = [
        ("sig_policy_qualifier_id", core.ObjectIdentifier),
        ("sig_qualifier", core.Any),
    ]


class SigPolicyQualifierInfos(core.SequenceOf):
    _child_spec = SigPolicyQualifierInfo


class SignaturePolicyId(core.Sequence):
    """RFC 5126, 5.8.1 (the signaturePolicyId choice of the identifier)."""

    _fields = [
        ("sig_policy_id", core.ObjectIdentifier),
        ("sig_policy_hash", OtherHashAlgAndValue),
        ("sig_policy_qualifiers", SigPolicyQualifierInfos, {"optional": True}),
    ]


def _sha256():
    """SHA-256 identifier without ``parameters`` (DOC-ICP-15.03, note 3)."""
    return algos.DigestAlgorithm({"algorithm": "sha256", "parameters": None})


def _assina(chave, dados):
    """Sign with the algorithms the policy accepts for each key type."""
    if isinstance(chave, rsa.RSAPrivateKey):
        return "sha256_rsa", chave.sign(dados, padding.PKCS1v15(), hashes.SHA256())
    if isinstance(chave, ec.EllipticCurvePrivateKey):
        return "sha256_ecdsa", chave.sign(dados, ec.ECDSA(hashes.SHA256()))
    raise ValueError(
        f"Key type not accepted by the AD-RB policy: {type(chave).__name__}"
    )


def assinar_cades_ad_rb(conteudo, certificado, chave, cadeia=()):
    """Detached CAdES (AD-RB, PA_AD_RB_v2_4) signature of ``conteudo``.

    Args:
        conteudo: exact bytes being signed.
        certificado: signer certificate (``cryptography``).
        chave: signer private key (RSA or EC).
        cadeia: other certificates to embed (the signer chain).

    Returns:
        DER of the CMS ``ContentInfo``, to be saved as the ``.p7s``.
    """
    cert_der = certificado.public_bytes(serialization.Encoding.DER)
    signatario = asn1_x509.Certificate.load(cert_der)
    # signing-certificate-v2 (RFC 5035). With SHA-256, the default,
    # hashAlgorithm is left out of the encoding (DOC-ICP-15.03, note 4).
    ess = tsp.ESSCertIDv2(
        {
            "cert_hash": hashlib.sha256(cert_der).digest(),
            "issuer_serial": {
                "issuer": [
                    asn1_x509.GeneralName({"directory_name": signatario.issuer})
                ],
                "serial_number": signatario.serial_number,
            },
        }
    )
    politica = SignaturePolicyId(
        {
            "sig_policy_id": POLITICA_OID,
            "sig_policy_hash": {
                "hash_algorithm": _sha256(),
                "hash_value": POLITICA_HASH,
            },
            # A single spuri qualifier pointing to the policy (note 1).
            "sig_policy_qualifiers": [
                {
                    "sig_policy_qualifier_id": OID_SPURI,
                    "sig_qualifier": core.IA5String(POLITICA_URI),
                }
            ],
        }
    )
    atributos = [
        cms.CMSAttribute({"type": "content_type", "values": ["data"]}),
        cms.CMSAttribute(
            {"type": "message_digest", "values": [hashlib.sha256(conteudo).digest()]}
        ),
        # Not mandated by AD-RB, but the policy itself warns that, without
        # time-stamps, later validation needs a time reference.
        cms.CMSAttribute(
            {
                "type": "signing_time",
                "values": [
                    cms.Time(
                        {"utc_time": datetime.now(timezone.utc).replace(microsecond=0)}
                    )
                ],
            }
        ),
        cms.CMSAttribute(
            {
                "type": "signing_certificate_v2",
                "values": [tsp.SigningCertificateV2({"certs": [ess]})],
            }
        ),
        cms.CMSAttribute(
            {"type": OID_SIG_POLICY_ID, "values": [core.Any.load(politica.dump())]}
        ),
    ]
    # DER encodes a SET OF in the order of its encodings (X.690, 11.6), and
    # the verifier hashes the attributes as it re-encodes them.
    assinados = cms.CMSAttributes(sorted(atributos, key=lambda item: item.dump()))
    algoritmo, assinatura = _assina(chave, assinados.dump())
    assinante = cms.SignerInfo(
        {
            "version": "v1",
            "sid": cms.SignerIdentifier(
                {
                    "issuer_and_serial_number": {
                        "issuer": signatario.issuer,
                        "serial_number": signatario.serial_number,
                    }
                }
            ),
            "digest_algorithm": _sha256(),
            "signed_attrs": assinados,
            "signature_algorithm": {"algorithm": algoritmo},
            "signature": assinatura,
        }
    )
    certificados = [signatario] + [
        asn1_x509.Certificate.load(item.public_bytes(serialization.Encoding.DER))
        for item in cadeia
    ]
    dados = cms.SignedData(
        {
            "version": "v1",
            "digest_algorithms": [_sha256()],
            # Detached: no eContent, the AEJ travels next to the .p7s.
            "encap_content_info": {"content_type": "data"},
            "certificates": certificados,
            "signer_infos": [assinante],
        }
    )
    return cms.ContentInfo({"content_type": "signed_data", "content": dados}).dump()
