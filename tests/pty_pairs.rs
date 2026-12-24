//! Exercise concurrent PTY allocation without running any child processes.
#[cfg(unix)]
#[test]
fn independent_terminals() {
    use std::{collections::HashSet, sync::Barrier, thread};
    let rounds = 32;
    let mut total = 0;
    for threads in [1, 4, 1] {
        let barrier = Barrier::new(threads);
        let mut errors = 0;
        let mut duplicates = 0;
        for _ in 0..rounds {
            let pairs = thread::scope(|scope| {
                let workers = (0..threads)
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
            errors += threads - pairs.len();
            let names: HashSet<_> = pairs.iter().map(|p| &p.0).collect();
            duplicates += pairs.len() - names.len();
        }
        println!(
            "Terminal batches: {rounds} width: {threads} duplicates: {duplicates} errors: {errors}"
        );
        total += errors + duplicates;
    }
    assert_eq!(total, 0);
}
