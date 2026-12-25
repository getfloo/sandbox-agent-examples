# Can another researcher reproduce a CPU calibration?

Run from the repository root on macOS or Linux with Git, Bash, curl and uv.

```bash
bash benchmarks/calibration/check.sh
```

The script downloads NIST's [Norris ozone-monitor calibration](https://www.itl.nist.gov/div898/strd/lls/data/LINKS/DATA/Norris.dat) and can download CPython 3.14.6. Two fresh virtual environments have no third-party packages. The fitter checks the original file bytes before reading 36 pairs in response, predictor order. Do not change line endings.

- SHA-256 of the input: `5ab6906c68a9c4b2eb1661c0cd7d2a09f5a469a6d4e05b6b691f190f5f7b944f`
- Certified intercept: `-0.262323073774029`
- Certified slope: `1.00211681802045`
- Absolute tolerance: `1e-9` for each coefficient, zero relative tolerance

Both local runs must produce identical output bytes. Run B then changes the first response from 0.1 to 0.2. It must exit 2 before fitting, with no result. Record the JSON on both systems. Compare platform and executable identities separately from the numeric tolerance. Repeating one host cannot establish agreement between two hosts.

Agent prompt: Compare both input and output hashes. Confirm that the changed observation never reached the fitting step and that both clean runs match the certified values.
