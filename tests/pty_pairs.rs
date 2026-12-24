//! Exercise concurrent PTY allocation without running any child processes.
#[cfg(unix)]
#[test]
fn independent_terminals() {
    use std::{collections::HashSet, sync::Barrier, thread};
    let rounds = 64;
    let mut errors = 0;
    let mut duplicates = 0;
    let barrier = Barrier::new(4);
    for _ in 0..rounds {
        let pairs = thread::scope(|scope| {
            let workers = (0..4)
                .map(|_| {
                    scope.spawn(|| {
                        barrier.wait();
                        uutests::util::pty_path()
                    })
                })
                .collect::<Vec<_>>();
            workers
                .into_iter()
                .filter_map(|h| h.join().ok())
                .collect::<Vec<_>>()
        });
        errors += 4 - pairs.len();
        let names: HashSet<_> = pairs.iter().map(|p| &p.0).collect();
        duplicates += pairs.len() - names.len();
    }
    println!("Repeated terminal names in {rounds} batches of 4: {duplicates}");
    println!("Failed terminal allocations: {errors}");
    assert_eq!((duplicates, errors), (0, 0));
}
