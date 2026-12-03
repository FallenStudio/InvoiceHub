//! One-shot OpenSSH askpass helper. It never initializes the desktop or the vault.

use std::io::{self, Read, Write};
use std::process::ExitCode;

pub const EXECUTABLE_ENV: &str = "INVOICE_HUB_SFTP_ASKPASS_EXE";
const PIPE_ENV: &str = "INVOICE_HUB_SFTP_ASKPASS_PIPE";
const MAX_PASSWORD_BYTES: usize = 1023;

pub fn run_if_requested() -> Option<ExitCode> {
    let pipe = std::env::var_os(PIPE_ENV)?;
    // OpenSSH passes exactly one positional prompt. Do not answer confirmation
    // or notification prompts, even if a pipe was left open.
    let allowed =
        std::env::args_os().count() == 2 && std::env::var_os("SSH_ASKPASS_PROMPT").is_none();
    let ok = allowed
        && pipe.to_str().is_some_and(|pipe| {
            open_pipe(pipe).is_some_and(|pipe| write_password(pipe, io::stdout().lock()).is_ok())
        });
    Some(if ok {
        ExitCode::SUCCESS
    } else {
        ExitCode::FAILURE
    })
}

fn write_password(pipe: impl Read, mut output: impl Write) -> io::Result<()> {
    let mut password = Vec::new();
    pipe.take((MAX_PASSWORD_BYTES + 1) as u64)
        .read_to_end(&mut password)?;
    if password.is_empty()
        || password.len() > MAX_PASSWORD_BYTES
        || password
            .iter()
            .any(|byte| matches!(byte, 0 | b'\r' | b'\n'))
    {
        return Err(io::ErrorKind::InvalidData.into());
    }
    output.write_all(&password)?;
    output.write_all(b"\n")?;
    output.flush()
}

#[cfg(unix)]
fn open_pipe(spec: &str) -> Option<std::os::unix::net::UnixStream> {
    std::os::unix::net::UnixStream::connect(spec).ok()
}

#[cfg(windows)]
fn open_pipe(spec: &str) -> Option<std::fs::File> {
    use std::fs::File;
    use std::os::windows::io::{AsRawHandle, FromRawHandle, OwnedHandle};
    use std::ptr;
    use windows_sys::Win32::Foundation::{DuplicateHandle, GENERIC_READ};
    use windows_sys::Win32::Storage::FileSystem::{GetFileType, FILE_TYPE_PIPE};
    use windows_sys::Win32::System::Threading::{
        GetCurrentProcess, OpenProcess, PROCESS_DUP_HANDLE,
    };

    let (worker, handle) = spec.split_once(':')?;
    let worker: u32 = worker.parse().ok()?;
    let handle: usize = handle.parse().ok()?;
    if !is_ssh_worker_ancestor(worker) {
        return None;
    }
    // Win32 OpenSSH starts askpass with its own stdio. Duplicate the read end
    // from our ancestor worker under the same account, without naming the pipe.
    unsafe {
        let process = OpenProcess(PROCESS_DUP_HANDLE, 0, worker);
        if process.is_null() {
            return None;
        }
        let process = OwnedHandle::from_raw_handle(process);
        let mut duplicate = ptr::null_mut();
        if DuplicateHandle(
            process.as_raw_handle(),
            handle as _,
            GetCurrentProcess(),
            &mut duplicate,
            GENERIC_READ,
            0,
            0,
        ) == 0
        {
            return None;
        }
        let file = File::from_raw_handle(duplicate);
        (GetFileType(duplicate) == FILE_TYPE_PIPE).then_some(file)
    }
}

#[cfg(windows)]
fn is_ssh_worker_ancestor(worker: u32) -> bool {
    use std::os::windows::io::{AsRawHandle, FromRawHandle, OwnedHandle};
    use windows_sys::Win32::Foundation::INVALID_HANDLE_VALUE;
    use windows_sys::Win32::System::Diagnostics::ToolHelp::{
        CreateToolhelp32Snapshot, Process32FirstW, Process32NextW, PROCESSENTRY32W,
        TH32CS_SNAPPROCESS,
    };

    unsafe {
        let snapshot = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
        if snapshot == INVALID_HANDLE_VALUE {
            return false;
        }
        let snapshot = OwnedHandle::from_raw_handle(snapshot);
        let mut parent = |pid| {
            let mut entry = PROCESSENTRY32W {
                dwSize: std::mem::size_of::<PROCESSENTRY32W>() as u32,
                ..Default::default()
            };
            let mut available = Process32FirstW(snapshot.as_raw_handle(), &mut entry);
            while available != 0 {
                if entry.th32ProcessID == pid {
                    return Some(entry.th32ParentProcessID);
                }
                available = Process32NextW(snapshot.as_raw_handle(), &mut entry);
            }
            None
        };
        worker != 0 && parent(std::process::id()).and_then(&mut parent) == Some(worker)
    }
}

#[cfg(not(any(unix, windows)))]
fn open_pipe(_: &str) -> Option<std::fs::File> {
    None
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn askpass_reads_one_password_and_rejects_other_input() {
        let mut output = Vec::new();
        write_password(&b"  literal \\ value  "[..], &mut output).unwrap();
        assert_eq!(output, b"  literal \\ value  \n");
        for invalid in [
            &b""[..],
            &b"two\nlines"[..],
            &[b'A'; MAX_PASSWORD_BYTES + 1],
        ] {
            let mut output = Vec::new();
            assert!(write_password(invalid, &mut output).is_err());
            assert!(output.is_empty());
        }
    }
}
