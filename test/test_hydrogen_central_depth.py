"""CentralDepth must give the depth that Transf computes at the line centre, also for hydrogen."""

from os.path import dirname, join

import numpy as np
import pytest

from pymodule.smelib import SME_DLL, libfile as smelib_libfile
from test_call import get_abund, get_atmo, get_linelist

DATADIR = join(dirname(__file__), "../share/libsme/")


def _hline(wave, excit, gflog, nlo, nup):
    # for hydrogen lines GAMQST and GAMVW hold the principal quantum numbers
    return {"species": np.array(["H 1"]),
            "atomic": np.array([[1.0, 1.0, wave, excit, gflog, 8.0, float(nlo), float(nup)]])}


def _calcium():
    full = get_linelist()
    return {"species": full["species"][:1], "atomic": full["atomic"][:1]}


LINES = {
    "H alpha": _hline(6562.801, 10.199, 0.710, 2, 3),
    "H beta": _hline(4861.323, 10.199, -0.020, 2, 4),
    "Br 11": _hline(16806.52, 12.749, -0.65, 4, 11),
    "Ca I": _calcium(),
}


@pytest.mark.parametrize("departures", [None, (0.7, 1.3)], ids=["lte", "nlte"])
@pytest.mark.parametrize("mode", [0, 2])
@pytest.mark.parametrize("name", LINES)
def test_central_depth_matches_transfer_at_line_centre(name, mode, departures):
    linelist = LINES[name]
    centre = float(linelist["atomic"][0, 2])
    dll = SME_DLL(smelib_libfile, DATADIR)
    try:
        dll.SetLibraryPath(DATADIR)
        dll.SetHlinopWarningMode(1)  # record only
        dll.InputLineList(linelist)
        dll.InputModel(5770, 4.44, 0.7, get_atmo())
        dll.InputAbund(lambda *_, **__: get_abund())
        dll.SetVWscale(1.0)
        dll.SetH2broad(True)
        dll.Ionization(0)
        dll.InputWaveRange(centre - 20.0, centre + 20.0)
        dll.Opacity()
        if departures is not None:
            b = np.ones((len(get_atmo()["temp"]), 2)) * departures
            dll.InputDepartureCoefficients(b, 0)
        dll.SetContinuumScatteringSourceMode(mode)
        wave = np.array([centre - 1.0, centre, centre + 1.0])
        _, _, line, continuum = dll.Transf([1.0], wave=wave)
        expected = 1.0 - line[0][1] / continuum[0][1]
        depth = np.asarray(dll.CentralDepth([1.0], 1e-4)).ravel()[0]
        assert 0.01 < abs(expected) < 1.0
        # CentralDepth reports 0 for a line in emission (Br 11 with this upper-level coefficient)
        assert depth == pytest.approx(max(expected, 0.0), abs=1e-6)
    finally:
        dll.SetContinuumScatteringSourceMode(0)
        dll.ResetDepartureCoefficients()
