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

## Do two different Python builds agree?

This separate portability check uses CPython 3.12.16 in two Linux images. Use Python 3.10+, curl and a verified local Docker engine. From the repository root, fetch missing images first.

```bash
docker pull python@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b
docker pull python@sha256:f78d4aeebc7903c6a445e7480e2d765dc0f67e6d235564e66f1f556172e60612
```

```bash
python3 -IB benchmarks/calibration/compare_images.py
```

The controller downloads the same NIST input and verifies its hash. The containers have networking disabled. Save both JSON records with the platform, image and interpreter hashes. Expect both coefficients to match the reference and each other, with zero relative tolerance.

```text
PASS 2 images, 36 pairs, both coefficients agree within 1e-9
PASS both changed inputs rejected before fitting
```

A trailing newline changes the digest and must stop both runs before fitting. Two images on one host establish a local comparison only. For a matching environment on another host, use the same image digest and architecture and verify the same executable hash.
