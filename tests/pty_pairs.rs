//! Exercise concurrent PTY allocation without running any child processes.
#[cfg(unix)]
#[test]
fn independent_terminals() {
    use std::{collections::HashSet, sync::Barrier, thread};
    let rounds = 200;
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
                .map(|h| h.join().unwrap())
                .collect::<Vec<_>>()
        });
        let names: HashSet<_> = pairs.iter().map(|p| &p.0).collect();
        duplicates += pairs.len() - names.len();
    }
    println!("Repeated terminal names in {rounds} batches of 4: {duplicates}");
    assert_eq!(duplicates, 0);
}
