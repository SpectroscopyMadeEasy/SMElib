"""First ionization energy of Nb.

The EOS table stored 6.879 eV for Nb I; NIST gives 6.75885 eV. The table keeps
the energy in whole meV, so 6.759 eV is stored. Calls XSAHA (POTI output), which
needs no model atmosphere.
"""

import ctypes as ct

import pytest

from pymodule.libtools import get_full_libfile

NB = 41


@pytest.fixture(scope="module")
def xsaha():
    lib = ct.CDLL(get_full_libfile())
    lib.xsaha_.restype = None

    def call(z, temperature, electron_density, atom_density, mode):
        poti = (ct.c_float * 6)()
        frct = (ct.c_double * 6)()
        lib.xsaha_(
            ct.byref(ct.c_int(z)),
            ct.byref(ct.c_float(temperature)),
            ct.byref(ct.c_float(electron_density)),
            ct.byref(ct.c_float(atom_density)),
            ct.byref(ct.c_int(6)),
            poti,
            frct,
            ct.byref(ct.c_int(mode)),
        )
        return list(poti), list(frct)

    return call


def test_nb_first_ionization_energy(xsaha):
    poti, _ = xsaha(NB, 5000.0, 1e12, 1e16, 2)
    assert poti[0] == pytest.approx(6.75885, abs=1.5e-3)
    # The higher stages were not changed
    assert poti[1] == pytest.approx(14.319, abs=1e-3)
    assert poti[2] == pytest.approx(25.039, abs=1e-3)


def test_nb_ionization_balance_at_5000_k(xsaha):
    # Saha ratio Nb II / Nb I at 5000 K, n_e = 1e12 cm-3, n_atom = 1e16 cm-3
    _, fractions = xsaha(NB, 5000.0, 1e12, 1e16, 2)
    ratio = fractions[1] / fractions[0]
    # 163.6 with the old 6.879 eV; 213 with 6.758 eV
    assert ratio == pytest.approx(213.1, rel=0.01)
