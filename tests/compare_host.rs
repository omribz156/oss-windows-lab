// External caller with the same argument shape as the Microsoft dispatcher.
// Only the three documented comparison outcomes are mapped to integers.
use diffutilslib::{cmp, diff};
use std::{ffi::OsString, process::ExitCode};

fn compare(name: &str, args: impl Iterator<Item = OsString>) -> i32 {
    let argv = std::iter::once(OsString::from(name)).chain(args).peekable();
    let code = match name {
        "diff" => diff::main(argv),
        "cmp" => cmp::main(argv),
        _ => unreachable!(),
    };
    (0_u8..=2)
        .find(|&n| code == ExitCode::from(n))
        .expect("unexpected comparison status") as i32
}

fn main() {
    for name in ["diff", "cmp"] {
        for (args, expected) in [
            (vec!["input", "expected"], 0),
            (vec!["input", "different"], 1),
            (vec!["input", "missing"], 2),
            (vec!["--invalid-option"], 2),
            (vec!["input", "expected"], 0),
        ] {
            assert_eq!(
                compare(name, args.into_iter().map(OsString::from)),
                expected
            );
        }
    }
    println!("HOST_RETURNED");
}
