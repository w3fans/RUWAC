//! Generated TLS identity for the disposable RDP test servers; test-only.
use ironrdp_server::tokio_rustls::rustls::pki_types::{
    CertificateDer, PrivateKeyDer, pem::PemObject,
};
use std::path::Path;
use x509_cert::der::Decode;

pub struct Identity {
    pub certs: Vec<CertificateDer<'static>>,
    pub priv_key: PrivateKeyDer<'static>,
    pub pub_key: Vec<u8>,
}

pub fn from_pem_files(cert: &Path, key: &Path) -> anyhow::Result<Identity> {
    let certs = CertificateDer::pem_file_iter(cert)?.collect::<Result<Vec<_>, _>>()?;
    let first = certs
        .first()
        .ok_or_else(|| anyhow::anyhow!("The generated certificate is empty"))?;
    let pub_key = x509_cert::Certificate::from_der(first)?
        .tbs_certificate
        .subject_public_key_info
        .subject_public_key
        .as_bytes()
        .ok_or_else(|| anyhow::anyhow!("The generated public key is not aligned"))?
        .to_owned();
    Ok(Identity {
        priv_key: PrivateKeyDer::from_pem_file(key)?,
        certs,
        pub_key,
    })
}
