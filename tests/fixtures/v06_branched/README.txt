Frozen v0.6.0 branched save captured from source commit
5f869336d8264d0f9fd2d72b3f7d19f07e955165 via the mock API. The gzip contains
the exact SQLite bytes whose SHA-256 is recorded in manifest.json. The author
exports were captured separately for each branch at the same time. This fixture
originates from the milestone 0.7 baseline; test code decompresses it to a
temporary path before opening it and never modifies these files.
