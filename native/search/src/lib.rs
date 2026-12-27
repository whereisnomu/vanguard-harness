//! Stateless scanner for buffers already read and authorized by the Python worker.

use std::{slice, str};

const BINARY: isize = -1;
const INVALID_UTF8: isize = -2;
const INVALID_ARGUMENT: isize = -3;

fn is_control_byte(byte: u8) -> bool {
    byte < 32 && !matches!(byte, b'\t' | b'\n' | b'\r' | 0x0b | 0x0c)
}

fn is_line_break(c: char) -> bool {
    matches!(
        c,
        '\n' | '\r'
            | '\u{b}'
            | '\u{c}'
            | '\u{1c}'
            | '\u{1d}'
            | '\u{1e}'
            | '\u{85}'
            | '\u{2028}'
            | '\u{2029}'
    )
}

fn scan(data: &[u8], needle: &str, output: &mut [usize]) -> isize {
    if needle.is_empty() || needle.chars().any(is_line_break) || output.is_empty() {
        return INVALID_ARGUMENT;
    }
    if data.iter().copied().any(is_control_byte) {
        return BINARY;
    }
    let text = match str::from_utf8(data) {
        Ok(text) => text.strip_prefix('\u{feff}').unwrap_or(text),
        Err(_) => return INVALID_UTF8,
    };
    if !text.contains(needle) {
        return 0;
    }

    // Match Python str.splitlines(), including CRLF as a single boundary.
    let (mut start, mut line, mut count) = (0, 0, 0);
    let mut after_cr = false;
    for (offset, c) in text.char_indices() {
        if after_cr && c == '\n' {
            start = offset + 1;
            after_cr = false;
            continue;
        }
        after_cr = false;
        if is_line_break(c) {
            if text[start..offset].contains(needle) {
                output[count] = line;
                count += 1;
                if count == output.len() {
                    return count as isize;
                }
            }
            line += 1;
            start = offset + c.len_utf8();
            after_cr = c == '\r';
        }
    }
    if text[start..].contains(needle) {
        output[count] = line;
        count += 1;
    }
    count as isize
}

#[no_mangle]
pub extern "C" fn vanguard_search_abi_version() -> u32 {
    1
}

/// The caller supplies live, non-overlapping buffers for the duration of this call.
/// Returns the number of zero-based line indices written, or a negative status code.
///
/// # Safety
/// Non-null pointers must reference readable input buffers of the supplied lengths.
/// `output` must reference `capacity` aligned, writable `usize` values and must not
/// overlap either input. All buffers must remain live throughout the call.
#[no_mangle]
pub unsafe extern "C" fn vanguard_search_scan(
    data: *const u8,
    data_len: usize,
    needle: *const u8,
    needle_len: usize,
    output: *mut usize,
    capacity: usize,
) -> isize {
    if (data.is_null() && data_len != 0)
        || needle.is_null()
        || output.is_null()
        || needle_len == 0
        || capacity == 0
        || capacity > 41
    {
        return INVALID_ARGUMENT;
    }
    let data = if data_len == 0 {
        &[]
    } else {
        slice::from_raw_parts(data, data_len)
    };
    let needle = match str::from_utf8(slice::from_raw_parts(needle, needle_len)) {
        Ok(needle) => needle,
        Err(_) => return INVALID_ARGUMENT,
    };
    scan(data, needle, slice::from_raw_parts_mut(output, capacity))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn splits_unicode_lines_and_strips_bom() {
        let mut output = [0; 8];
        let count = scan(
            "\u{feff}a\r\nёж\u{2028}x\u{b}ёж\u{c}end".as_bytes(),
            "ёж",
            &mut output,
        );
        assert_eq!(count, 2);
        assert_eq!(&output[..2], &[1, 3]);
    }

    #[test]
    fn classifies_before_matching_and_bounds_results() {
        let mut output = [0; 1];
        assert_eq!(scan(b"needle\0\xff", "needle", &mut output), BINARY);
        assert_eq!(scan(b"needle\xff", "needle", &mut output), INVALID_UTF8);
        assert_eq!(scan(b"a\na\n", "a", &mut output), 1);
        assert_eq!(output, [0]);
        assert_eq!(scan(b"a", "\n", &mut output), INVALID_ARGUMENT);
    }
}
