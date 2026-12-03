//! OS-backed storage for the authenticated source credential commands.

use std::fmt;
use std::sync::Mutex;

use serde_json::{json, Map, Value};

const MAX_SECRET_BYTES: usize = 8192;
static STORE: Mutex<()> = Mutex::new(());

#[derive(PartialEq, Eq)]
pub struct Secret(String);

impl fmt::Debug for Secret {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str("<redacted>")
    }
}

#[derive(Debug, PartialEq, Eq)]
pub enum Action {
    Put(String, Secret),
    Get(String),
    Has(String),
    Delete(String),
}

impl Action {
    pub fn parse(command: &str, object: &Map<String, Value>) -> Option<Self> {
        let id = object.get("credential_id")?.as_str()?;
        if id.len() != 32
            || !id
                .bytes()
                .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
        {
            return None;
        }
        let id = id.to_owned();
        match (command, object.len()) {
            ("credential_put", 3) => {
                let value = object.get("secret")?.as_str()?;
                if value.is_empty() || value.len() > MAX_SECRET_BYTES || value.contains('\0') {
                    return None;
                }
                Some(Self::Put(id, Secret(value.to_owned())))
            }
            ("credential_get", 2) => Some(Self::Get(id)),
            ("credential_has", 2) => Some(Self::Has(id)),
            ("credential_delete", 2) => Some(Self::Delete(id)),
            _ => None,
        }
    }

    pub fn name(&self) -> &'static str {
        match self {
            Self::Put(..) => "credential_put",
            Self::Get(_) => "credential_get",
            Self::Has(_) => "credential_has",
            Self::Delete(_) => "credential_delete",
        }
    }

    pub fn execute(self) -> Value {
        self.apply()
            .unwrap_or_else(|()| json!({"ok": false, "code": "credential_store_unavailable"}))
    }

    fn apply(self) -> Result<Value, ()> {
        // A locked keychain may be waiting for the user. Decline overlapping
        // calls so a timed-out mutation cannot race its later cleanup.
        let _guard = STORE.try_lock().map_err(|_| ())?;
        match self {
            Self::Put(id, secret) => native::put(&target(&id), secret.0.as_bytes())?,
            Self::Get(id) => {
                let secret = native::get(&target(&id))?
                    .map(|bytes| String::from_utf8(bytes).map_err(|_| ()))
                    .transpose()?;
                return Ok(json!({"ok": true, "secret": secret}));
            }
            Self::Has(id) => return Ok(json!({"ok": true, "present": native::has(&target(&id))?})),
            Self::Delete(id) => native::delete(&target(&id))?,
        }
        Ok(json!({"ok": true}))
    }
}

fn target(id: &str) -> String {
    format!("InvoiceHub.source.{id}")
}

#[cfg(target_os = "macos")]
mod native {
    use security_framework::passwords::{
        delete_generic_password_options, generic_password, set_generic_password_options,
        PasswordOptions,
    };

    const ITEM_NOT_FOUND: i32 = -25300;

    fn options(target: &str) -> PasswordOptions {
        // The preview uses ad-hoc signing and has no data-protection access group.
        // Use the local file-based Keychain through the SecItem API.
        let mut options = PasswordOptions::new_generic_password(target, "InvoiceHub");
        options.set_access_synchronized(Some(false));
        options
    }

    pub fn put(target: &str, bytes: &[u8]) -> Result<(), ()> {
        set_generic_password_options(bytes, options(target)).map_err(|_| ())
    }

    pub fn get(target: &str) -> Result<Option<Vec<u8>>, ()> {
        match generic_password(options(target)) {
            Ok(bytes) => Ok(Some(bytes)),
            Err(err) if err.code() == ITEM_NOT_FOUND => Ok(None),
            Err(_) => Err(()),
        }
    }

    pub fn has(target: &str) -> Result<bool, ()> {
        // Determine presence without requesting access to the protected data.
        use security_framework::item::{ItemClass, ItemSearchOptions};
        let result = ItemSearchOptions::new()
            .class(ItemClass::generic_password())
            .service(target)
            .account("InvoiceHub")
            .load_attributes(true)
            .limit(1)
            .search();
        match result {
            Ok(_) => Ok(true),
            Err(err) if err.code() == ITEM_NOT_FOUND => Ok(false),
            Err(_) => Err(()),
        }
    }

    pub fn delete(target: &str) -> Result<(), ()> {
        match delete_generic_password_options(options(target)) {
            Ok(()) => Ok(()),
            Err(err) if err.code() == ITEM_NOT_FOUND => Ok(()),
            Err(_) => Err(()),
        }
    }
}

#[cfg(windows)]
mod native {
    use std::{ffi::c_void, ptr, slice};
    use windows_sys::Win32::Foundation::{GetLastError, ERROR_NOT_FOUND};
    use windows_sys::Win32::Security::Credentials::{
        CredDeleteW, CredFree, CredReadW, CredWriteW, CREDENTIALW, CRED_MAX_CREDENTIAL_BLOB_SIZE,
        CRED_PERSIST_LOCAL_MACHINE, CRED_TYPE_GENERIC,
    };

    use super::MAX_SECRET_BYTES;

    const CHUNK_SIZE: usize = CRED_MAX_CREDENTIAL_BLOB_SIZE as usize;
    const PARTS: usize = (2 + MAX_SECRET_BYTES).div_ceil(CHUNK_SIZE);

    fn target_wide(target: &str, index: usize) -> Vec<u16> {
        let name = if index == 0 {
            target.to_owned()
        } else {
            format!("{target}.{index}")
        };
        name.encode_utf16().chain([0]).collect()
    }

    fn read_part(target: &str, index: usize) -> Result<Option<Vec<u8>>, ()> {
        let name = target_wide(target, index);
        let mut credential = ptr::null_mut();
        // CredReadW returns a single allocation containing the blob. Copy only
        // the bounded blob, then free the allocation on every successful read.
        unsafe {
            if CredReadW(name.as_ptr(), CRED_TYPE_GENERIC, 0, &mut credential) == 0 {
                return if GetLastError() == ERROR_NOT_FOUND {
                    Ok(None)
                } else {
                    Err(())
                };
            }
            let entry = &*credential;
            let size = entry.CredentialBlobSize as usize;
            let result = if (1..=CHUNK_SIZE).contains(&size) && !entry.CredentialBlob.is_null() {
                Ok(Some(
                    slice::from_raw_parts(entry.CredentialBlob, size).to_vec(),
                ))
            } else {
                Err(())
            };
            CredFree(credential.cast::<c_void>());
            result
        }
    }

    pub fn put(target: &str, bytes: &[u8]) -> Result<(), ()> {
        let mut encoded = (bytes.len() as u16).to_be_bytes().to_vec();
        encoded.extend_from_slice(bytes);
        // Credential Manager caps one blob at 2560 bytes. Write the first part
        // last so it can indicate a complete record for this fresh handle.
        for index in (0..encoded.len().div_ceil(CHUNK_SIZE)).rev() {
            let mut name = target_wide(target, index);
            let start = index * CHUNK_SIZE;
            let end = (start + CHUNK_SIZE).min(encoded.len());
            let blob = &mut encoded[start..end];
            let entry = CREDENTIALW {
                Type: CRED_TYPE_GENERIC,
                TargetName: name.as_mut_ptr(),
                Persist: CRED_PERSIST_LOCAL_MACHINE,
                CredentialBlobSize: blob.len() as u32,
                CredentialBlob: blob.as_mut_ptr(),
                ..Default::default()
            };
            if unsafe { CredWriteW(&entry, 0) } == 0 {
                return Err(());
            }
        }
        Ok(())
    }

    pub fn get(target: &str) -> Result<Option<Vec<u8>>, ()> {
        let Some(mut data) = read_part(target, 0)? else {
            return Ok(None);
        };
        let length =
            u16::from_be_bytes(data.get(..2).ok_or(())?.try_into().map_err(|_| ())?) as usize;
        if !(1..=MAX_SECRET_BYTES).contains(&length) {
            return Err(());
        }
        for index in 1..(length + 2).div_ceil(CHUNK_SIZE) {
            data.extend_from_slice(&read_part(target, index)?.ok_or(())?);
        }
        if data.len() != length + 2 {
            return Err(());
        }
        Ok(Some(data.split_off(2)))
    }

    pub fn has(target: &str) -> Result<bool, ()> {
        Ok(read_part(target, 0)?.is_some())
    }

    pub fn delete(target: &str) -> Result<(), ()> {
        for index in (0..PARTS).rev() {
            let name = target_wide(target, index);
            if unsafe { CredDeleteW(name.as_ptr(), CRED_TYPE_GENERIC, 0) } == 0
                && unsafe { GetLastError() } != ERROR_NOT_FOUND
            {
                return Err(());
            }
        }
        Ok(())
    }
}

#[cfg(not(any(target_os = "macos", windows)))]
mod native {
    pub fn put(_: &str, _: &[u8]) -> Result<(), ()> {
        Err(())
    }
    pub fn get(_: &str) -> Result<Option<Vec<u8>>, ()> {
        Err(())
    }
    pub fn has(_: &str) -> Result<bool, ()> {
        Err(())
    }
    pub fn delete(_: &str) -> Result<(), ()> {
        Err(())
    }
}
