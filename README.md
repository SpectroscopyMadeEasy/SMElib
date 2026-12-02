[![make](https://github.com/SpectroscopyMadeEasy/SMElib/actions/workflows/make.yml/badge.svg?branch=master)](https://github.com/SpectroscopyMadeEasy/SMElib/actions/workflows/make.yml)

# SMElib

The C and Fortran spectral-synthesis library used by [PySME](https://github.com/SpectroscopyMadeEasy/PySME).

Important version notes:

- Versions older than v6.0.7 have less accurate hydrogen-line wings because of an earlier EOS error.
- macOS x86/Intel release binaries are not provided from v6.13.13 onward.

Users of versions older than v6.0.7 should update.

The classic IDL version of SME is available from [STScI](http://www.stsci.edu/~valenti/sme.html).
SME was introduced by [Valenti & Piskunov (1996)](https://ui.adsabs.harvard.edu/abs/1996A%26AS..118..595V).

## Documentation

- [Versions and branches](docs/versioning_and_branches.md)
- [Testing](test/README.md)
- [Brackett Stark-profile convolution](docs/brackett_stark_convolution.md)
- [Continuum scattering source](docs/continuum_scattering_source.md)
- [Changelog](CHANGELOG.md)

## Download

Compiled libraries for Linux and macOS are attached to [GitHub Releases](https://github.com/SpectroscopyMadeEasy/SMElib/releases).
Depending on the platform, `libgfortran` may also be required.

## CI and releases

- `develop` contains integration work for the next release.
- `master` is the release branch.
- Precompiled artifacts are published only for tags matching `v*`.

See [Versions and branches](docs/versioning_and_branches.md) for the version scheme and branch roles.

## Data files

SMElib requires the files installed in `share/libsme`.
Set their location with `SetLibraryPath`, inspect it with `GetLibraryPath`, and list the required files with `GetDataFiles`.

## Isotopologue interface

The three functions take an argument count and an array of pointers
(`int n, void *arg[]`). In the order below, scalars are passed by address
and arrays by a pointer to their first element.

| Function | Arguments in order |
| --- | --- |
| `SetIsotopologues` | `int *nlines`, `int ids[nlines]`, `int *nk`, `double scale[nk]`, `double B[nk]` (K), `double mass[nk]` (u) |
| `GetIsotopologueState` | Five outputs, `int *enabled`, `int *nlines`, `int *nk`, `uint64_t *generation`, `uint64_t *checksum` |
| `GetIsotopologueDiagnostic` | `int *line`, `int *layer` (both zero-based), `double out[5]` |

After `InputLineList`, install IDs in loaded line order. ID −1 uses the parent
species. IDs 0 through `nk - 1` select the table row supplying the multiplier
`scale * exp(B/T)` and absorber mass. The setter validates and copies the IDs
and table together. With `ids=NULL` it reuses the current IDs. Counts
`(nlines, nk) = (0, 0)` clear the mapping and disable isotope treatment.
Loading a new line list clears the previous mapping.

A successful set or clear invalidates prepared line data, precomputed ranges
and strength masks, active-line indices, and ALMAX reuse. `GetLineRange`
returns each line centre at both ends until the next preparation. The state
query returns the current dimensions, generation and checksum of IDs and table.
The diagnostic is for tests. For a prepared line and layer, it returns the
population multiplier, absorber mass (u), Doppler width (DOPL), ABO mass (u)
and ABO velocity (m/s). The last two values are NaN when ABO is inactive.

## Build

Building from source requires C++, Fortran, Autoconf, Automake, and Libtool.

```bash
git clone --recursive https://github.com/SpectroscopyMadeEasy/SMElib.git
cd SMElib
./bootstrap
./configure --prefix="$PWD"
make install
```

The library is installed in `lib`; its data files are installed in `share/libsme`.
The hydrogen line profiles come from the submodule `external/hlinop`; in an existing clone, run `git submodule update --init` (a source archive from GitHub does not contain it).

If the linker cannot find `libgfortran`, locate it with the compiler and add its directory to `LDFLAGS`.
Compiler selection can be set explicitly with `CXX` and `F77`.

On macOS, a moved `.dylib` may require its install name to be updated with `install_name_tool`.

## Contributing

Contributions are very welcome. Please open pull requests against the `develop` branch (`master` only receives releases); see [CONTRIBUTING.md](CONTRIBUTING.md).
