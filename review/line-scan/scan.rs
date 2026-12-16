// Equivalent boundary rules to GCC 14 gcc/input.cc. Bytes, not Unicode code points.
fn find_end_of_line(s: &[u8]) -> Option<usize> {
    for (i, &b) in s.iter().enumerate() {
        if b == b'\n' { return Some(i); }
        if b == b'\r' { return Some(i + usize::from(*s.get(i + 1)? == b'\n')); }
    }
    None
}

// Harness supplies a valid array of length n and a positive initial window.
#[no_mangle]
pub unsafe extern "C" fn scan(ptr: *const u8, n: usize, cap: usize, resume: i32) -> u64 {
    let text = std::slice::from_raw_parts(ptr, n);
    let (mut start, mut cursor, mut end) = (0usize, 0usize, n.min(cap));
    let mut hash = 0u64;
    while start < n {
        if let Some(pos) = find_end_of_line(&text[cursor..end]) {
            start = cursor + pos + 1;
            hash = hash.wrapping_mul(65599).wrapping_add(start as u64);
            cursor = start;
        } else if end == n {
            if text[n-1] == b'\r' {
                hash = hash.wrapping_mul(65599).wrapping_add(n as u64);
            }
            break;
        } else {
            cursor = if resume != 0 && end > start { end - 1 } else { start };
            end = n.min(end * 2);
        }
    }
    hash
}
