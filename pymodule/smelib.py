""" Wrapper for SME C library """

import ctypes
import operator
import os
from os.path import dirname, abspath, join
import numpy as np
import logging

from ctypes import cdll
from .libtools import get_full_libfile

# Load the library
libfile = get_full_libfile()
cdll.LoadLibrary(libfile)

from . import _smelib

logger = logging.getLogger(__name__)

CURRENT_LIB = None
def reload_lib(libfile):
    global _smelib
    global CURRENT_LIB
    if libfile != CURRENT_LIB:
        del _smelib
        cdll.LoadLibrary(libfile)
        from . import _smelib
    CURRENT_LIB = libfile

class SME_DLL:
    """ Object Oriented interface for the SME C library """

    def __init__(self, libfile=None, datadir=None):
        self.libfile = libfile
        reload_lib(libfile)

        if hasattr(_smelib, "SetHlinopWarningMode"):
            _smelib.SetHlinopWarningMode(1)
        
        if datadir is not None:
            self.SetLibraryPath(datadir)

        self.check_data_files_exist()

    @property
    def datadir(self):
        """str: Expected directory of the data files"""
        return self.GetLibraryPath()

    @datadir.setter
    def datadir(self, value):
        self.SetLibraryPath(value)

    @property
    def file(self):
        """str: (Expected) Location of the library file"""
        return libfile

    def check_data_files_exist(self):
        """
        Checks if required data files for the SME library exist.
        If they dont exist, SME will just segfault, without any hint.

        Raises
        ------
        FileNotFoundError
            If any of the files don't exist
        """
        names = self.GetDataFiles()
        directory = self.GetLibraryPath()
        for name in names:
            n = os.path.join(directory, name)
            if not os.path.exists(n):
                raise FileNotFoundError(
                    "Could not find required data file {name} in library directory {directory}".format(
                        name=name, directory=directory
                    )
                )

    def SMELibraryVersion(self):
        """ Return SME library version """
        return _smelib.LibraryVersion()

    def GetLibraryPath(self):
        """ Get the data file directory """
        return _smelib.GetLibraryPath()

    def GetDataFiles(self):
        """ Get the required data files """
        files =_smelib.GetDataFiles()
        return files.split(";")

    def SetLibraryPath(self, libpath):
        """ Set the path to the library """
        _smelib.SetLibraryPath(libpath)

    def InputWaveRange(self, wfirst, wlast):
        """
        Read in Wavelength range

        Will raise an exception if wfirst is larger than wlast

        Parameters
        ----------
        wfirst : float
            first wavelength of the segment
        wlast : float
            last wavelength of the segment
        """
        _smelib.InputWaveRange(wfirst, wlast)

        self.wfirst = wfirst
        self.wlast = wlast

    def SetVWscale(self, gamma6):
        """
        Set van der Waals scaling factor

        Parameters
        ----------
        gamma6 : float
            van der Waals scaling factor
        """
        _smelib.SetVWscale(gamma6)
        self.vw_scale = gamma6

    def SetH2broad(self, h2_flag=True):
        """ Set flag for H2 molecule """
        if h2_flag:
            _smelib.SetH2broad()
            self.h2broad = True
        else:
            _smelib.ClearH2broad()
            self.h2broad = False

    def ClearH2broad(self):
        """ Clear flag for H2 molecule """
        self.SetH2broad(False)

    def SetContinuumScatteringSourceMode(self, mode):
        """Set scattering source mode: 0=Planck, 1=continuum-only J, 2=line-inclusive J."""
        _smelib.SetContinuumScatteringSourceMode(int(mode))

    def ScatteringFeautrierGreyTest(self, epsilon, tau_max, ndepth=128):
        """Return the surface (J/B, S/B) for the mode-2 grey diagnostic."""
        return _smelib.ScatteringFeautrierGreyTest(float(epsilon), float(tau_max), int(ndepth))

    def SetContinuumOpacityGrid(
        self, mode="exact", base_step=1.0, rtol=1e-3, min_step=1e-3
    ):
        """Configure exact, adaptive, or fixed continuum-opacity evaluation."""
        if isinstance(mode, (int, float)) and not isinstance(mode, bool):
            base_step = float(mode)
            mode_id = 2
        else:
            mode_id = {"exact": 0, "adaptive": 1, "fixed": 2}[str(mode).lower()]
        _smelib.SetContinuumOpacityGrid(mode_id, base_step, rtol, min_step)

    def GetContinuumOpacityGridStats(self):
        keys = ("queries", "exact_calls", "nodes", "refined_intervals", "max_test_error")
        return dict(zip(keys, _smelib.GetContinuumOpacityGridStats()))

    def SetEosWarmStartMode(self, mode):
        """Enable or disable exact EOS history reuse."""
        _smelib.SetEosWarmStartMode(int(mode))

    def SetHlinopWarningMode(self, mode):
        """Set HLINPROF->HLINOP warning mode (0=stderr, 1=record-only, 2=off)."""
        if hasattr(_smelib, "SetHlinopWarningMode"):
            _smelib.SetHlinopWarningMode(int(mode))

    def GetHlinopWarnings(self):
        """Return and clear the last HLINPROF->HLINOP warning summary, if any."""
        if hasattr(_smelib, "GetHlinopWarnings"):
            return _smelib.GetHlinopWarnings()
        return ""

    def SetHydrogenProfileMode(self, mode):
        """Hydrogen line profiles: 1 = broadening mechanisms convolved (default), 0 = earlier."""
        _smelib.SetHydrogenProfileMode(int(mode))

    def GetHydrogenProfileMode(self):
        """Current hydrogen line profile mode."""
        return _smelib.GetHydrogenProfileMode()

    def SetHydrogenOccupation(self, mode, neutral_scale=0.0):
        """Occupation probabilities of H I levels: mode 0 = off (default), 1 = on;
        neutral_scale scales the Hummer & Mihalas neutral-perturber term (0 = off)."""
        _smelib.SetHydrogenOccupation(int(mode), float(neutral_scale))

    def GetHydrogenOccupationMode(self):
        """Current occupation-probability mode."""
        return _smelib.GetHydrogenOccupationMode()

    def SetHydrogenTB09(self, mode, dlo=2.0, dhi=1.5, path=""):
        """Balmer H10-H22: blend the Stehle & Hutcheon profiles with Tremblay & Bergeron (2009) from DLO
        dex below each line's last tabulated Stehle density (weight 0) to DHI dex below it (weight 1).
        mode 0 = off (default), 1 = on; path: SYNSPEC's data/tremblay.dat, used unchanged (default: the
        data directory's tremblay.dat; not distributed with SMElib: data/tremblay.dat of the TLUSTY 208 /
        SYNSPEC 54 package, https://www.as.arizona.edu/~hubeny/tlusty208-package/tl208-s54.tar.gz)."""
        _smelib.SetHydrogenTB09(int(mode), float(dlo), float(dhi), str(path))

    def GetHydrogenTB09Mode(self):
        """Current Stehle -> TB09 blending mode (0 or 1)."""
        return _smelib.GetHydrogenTB09Mode()

    def SetWavelengthMedium(self, medium):
        """Medium of the wavelengths given to SMElib: "air" (above 2000 A) or "vac"."""
        _smelib.SetWavelengthMedium(str(medium))

    def GetWavelengthMedium(self):
        """Wavelength medium: "air", "vac" or "unset" (the earlier behaviour)."""
        return _smelib.GetWavelengthMedium()

    def _log_hlinop_warnings(self):
        message = self.GetHlinopWarnings()
        if message:
            logger.warning("%s", message)

    def InputLineList(self, linelist):
        """
        Read in line list

        Parameters
        ---------
        atomic : array of size (nlines, 8)
            atomic linelist data for each line
            fields are: atom_number, ionization, wlcent, excit, gflog, gamrad, gamqst, gamvw
        species : array(string) of size (nlines,)
            names of the elements (with Ionization level)
        """
        atomic = linelist["atomic"].T
        species = linelist["species"]
        species = np.asarray(species, "S8")

        _smelib.InputLineList(species, atomic)
        self.linelist = linelist

    def _call_isotopologue_function(self, name, *pointers):
        # Resolve on use so importing this wrapper still works with older DLLs.
        if not hasattr(self, "_isotope_library"):
            # Use the same process-global state as _smelib.InputLineList.
            # POSIX looks up dependencies through the extension handle. On
            # Windows use the DLL this module loaded before importing _smelib.
            handle_path = libfile if os.name == "nt" else _smelib.__file__
            self._isotope_library = ctypes.PyDLL(handle_path)  # keep the GIL
        try:
            function = getattr(self._isotope_library, name)
        except AttributeError as exc:
            raise RuntimeError(f"The loaded SMElib does not export {name}") from exc
        function.argtypes = (ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))
        function.restype = ctypes.c_char_p
        args = (ctypes.c_void_p * len(pointers))(*pointers)
        message = function(len(args), args)
        if message:
            raise RuntimeError(message.decode())

    def SetIsotopologues(self, nlines, ids, nk, scale, B, mass):
        """Install copied per-line IDs and a (scale, B in K, mass in u) table.

        Use -1 for unlabelled lines, None to reuse the current IDs, or zero
        counts to clear. A successful call clears precomputed selection and
        line ranges. Reload when an edit changes a line's isotope identity.
        """
        nlines, nk = operator.index(nlines), operator.index(nk)
        if not (0 <= nlines <= np.iinfo(np.intc).max and 0 <= nk <= np.iinfo(np.intc).max):
            raise ValueError("nlines and nk must be nonnegative C int counts")
        if ids is not None:
            ids = np.asarray(ids)
            if ids.shape != (nlines,) or (ids.size and ids.dtype.kind not in "iu"):
                raise ValueError("ids must be a one-dimensional integer array of length nlines")
            if ids.size and (int(ids.min()) < np.iinfo(np.intc).min or
                             int(ids.max()) > np.iinfo(np.intc).max):
                raise ValueError("id outside C int range")
            ids = np.require(ids, dtype=np.intc, requirements=["C", "A"])
        columns = [np.require(v, dtype=np.float64, requirements=["C", "A"])
                   for v in (scale, B, mass) if v is not None]
        if any(v.shape != (nk,) for v in columns) or (nk and len(columns) != 3):
            raise ValueError("scale, B and mass must each have length nk")
        count, rows = ctypes.c_int(nlines), ctypes.c_int(nk)
        table = [v.ctypes.data for v in columns] if nk else [None, None, None]
        self._call_isotopologue_function(
            "SetIsotopologues", ctypes.addressof(count),
            None if ids is None else ids.ctypes.data, ctypes.addressof(rows),
            *table)

    def GetIsotopologueState(self):
        """Return (enabled, current line count, table rows, generation, checksum)."""
        enabled, nlines, nk = ctypes.c_int(), ctypes.c_int(), ctypes.c_int()
        generation, checksum = ctypes.c_uint64(), ctypes.c_uint64()
        outputs = (enabled, nlines, nk, generation, checksum)
        self._call_isotopologue_function("GetIsotopologueState",
                                         *map(ctypes.addressof, outputs))
        return bool(enabled.value), nlines.value, nk.value, generation.value, checksum.value

    def GetIsotopologueDiagnostic(self, line, layer):
        """Test-only, read-only double evaluation for a prepared line and layer.

        Return population multiplier, Doppler mass (u), dimensionless DOPL,
        ABO mass (u) and VBAR (m/s). Inactive ABO entries are NaN.
        """
        indices = [operator.index(i) for i in (line, layer)]
        if any(i < 0 or i > np.iinfo(np.intc).max for i in indices):
            raise ValueError("line and layer must be nonnegative C int indices")
        line, layer = map(ctypes.c_int, indices)
        out = (ctypes.c_double * 5)()
        self._call_isotopologue_function("GetIsotopologueDiagnostic",
                                         ctypes.addressof(line), ctypes.addressof(layer),
                                         ctypes.addressof(out))
        return tuple(out)

    def OutputLineList(self):
        """
        Return line list

        Returns
        -------
        atomic : array of size (nlines, 6)
            relevant data of the linelist
            wlcent, excit, gflog, gamrad, gamqst, gamvw
        """
        return _smelib.OutputLineList()

    @staticmethod
    def SelectStrongLinesByBins(
        wavelength, metric, bin_width=0.2, threshold=0.001, valid_mask=None
    ):
        """Select lines by cumulative metric within wavelength bins."""
        wavelength = np.ascontiguousarray(wavelength, dtype=np.float64)
        metric = np.ascontiguousarray(metric, dtype=np.float64)
        if wavelength.ndim != 1 or metric.ndim != 1:
            raise ValueError("wavelength and metric must be one-dimensional")
        if wavelength.shape != metric.shape:
            raise ValueError("wavelength and metric must have the same shape")
        if valid_mask is None:
            valid = np.ones(wavelength.shape, dtype=np.uint8)
        else:
            valid = np.ascontiguousarray(valid_mask, dtype=np.uint8)
            if valid.ndim != 1 or valid.shape != wavelength.shape:
                raise ValueError("valid_mask must have the same shape as wavelength")
        return np.asarray(
            _smelib.SelectStrongLinesByBins(
                wavelength,
                metric,
                valid,
                float(bin_width),
                float(threshold),
            ),
            dtype=bool,
        )

    def UpdateLineList(self, atomic, species, index):
        """
        Change line list parameters

        Parameters
        ---------
        atomic : array of size (nlines, 8)
            atomic linelist data for each line
            fields are: atom_number, ionization, wlcent, excit, gflog, gamrad, gamqst, gamvw
        species : array(string) of size (nlines,)
            names of the elements (with Ionization level)
        index : array(int) of size (nlines,)
            indices of the lines to update relative to the overall linelist
        """
        atomic = atomic.T

        _smelib.UpdateLineList(
            species,
            atomic,
            index,
        )

    def InputModel(self, teff, grav, vturb, atmo):
        """ Read in model atmosphere

        Parameters
        ---------
        teff : float
            effective Temperature in Kelvin
        grav : float
            surface gravity in log10(cgs)
        vturb : float
            turbulence velocity in km/s
        atmo : Atmo
            atmosphere structure (see Atmo for details)
        """

        if teff <= 0:
            raise ValueError("Temperature must be positive (unit is Kelvin)")
        if vturb < 0:
            raise ValueError("Turbulence velocity must be positive or zero")

        motype = atmo["depth"]
        depth = atmo[motype]
        ndepth = len(depth)
        temp = atmo["temp"]
        xne = atmo["xne"]
        xna = atmo["xna"]
        rho = atmo["rho"]
        vt = np.full(ndepth, vturb) if np.size(vturb) == 1 else vturb
        wlstd = atmo["wlstd"]
        opflag = atmo["opflag"].astype(np.int16)

        kwargs = {}
        if atmo["geom"] == "SPH":
            kwargs["radius"] = atmo["radius"]
            kwargs["height"] = atmo["height"]
            motype = "SPH"

        _smelib.InputModel(teff, grav, wlstd, motype, opflag, depth, temp,
                             xne, xna, rho, vt, **kwargs)

    def InputAbund(self, abund):
        """
        Pass abundances to radiative transfer code.

        Calculate elemental abundances from abundance pattern and metallicity.
        Metallicity adjustment is not applied to H or He.
        Renormalize abundances after applying metallicity.
        Introduced limiter in case the proposed step in abundance is too large.

        Parameters
        ---------
        abund : Abund
            abundance structure to be passed (see Abund for more details)
        """
        abund = abund("sme", raw=True)
        _smelib.InputAbund(abund)

    def Opacity(self):
        """ Calculate opacities """
        _smelib.Opacity()

    def GetOpacity(self, switch, species=None, key=None):
        """
        Returns specific cont. opacity, different output depending on the input

        Parameters
        ----------
        switch : str
            one of [COPSTD, COPRED, COPBLU, AHYD, AH2P, AHMIN, SIGH, AHE1, AHE2,
            AHEMIN, SIGHE, ACOOL, ALUKE, AHOT, SIGEL, SIGH2]
        key : str, optional
            for ACOOL, one of [new, old, fraction]
        species : str, optional
            for ACOOL and ALUKE it specifies the element
            ACOOL: C1, Mg1, Al1, Si1, Fe1, CH, NH, OH
            ALUKE: N1, O1, Mg2, Si2, Ca2
        """
        return _smelib.GetOpacity(switch, key=key, species=species)

    def Ionization(self, ion=0):
        """
        Calculate ionization balance for current atmosphere and abundances.
        Ionization state is stored in the external library.
        Ion is a bit flag with values (add them together to use multiple):

        :1: adopt particle number densities from EOS
        :2: adopt electron number densities from EOS
        :4: adopt gas densities (g/cm^3) from EOS

        instead of using values from model atmosphere. Different abundance patterns
        in the model atmosphere (usually scaled solar) and SME (may be non-solar)
        can affect line shape, e.g. shape of hydrogen lines.

        Parameters
        ----------
        ion : int
            flag that determines the behaviour of the C function
        """
        _smelib.Ionization(ion)

    def GetDensity(self):
        """
        Retrieve density in each layer

        Returns
        -------
        density : array of size (ndepth,)
            Density of the atmosphere in each layer
        """
        return _smelib.GetDensity()

    def GetNatom(self):
        """
        Get XNA

        Returns
        -------
        XNA : array of size (ndepth,)
            XNA in each layer
        """
        return _smelib.GetNatom()

    def GetNelec(self):
        """
        Get XNE (Electron number density) for each layer in the atmosphere

        Returns
        -------
        XNE : array of size (ndepth,)
            XNE in each layer
        """
        return _smelib.GetNelec()

    def Transf(
        self,
        mu,
        wave=None,
        nwmax=400000,
        accrt=1e-4,
        accwi=3e-3,
        keep_lineop=False,
        long_continuum=True,
    ):
        """
        Radiative Transfer Calculation

        Perform the radiative transfer calculation thorugh the atmosphere
        Requires that all parameters have been set beforehand

        Parameters
        ---------
        mu : array of shape (nmu,)
            mu angles (1 - cos(phi)) of different limb points along the stellar surface
        accrt : float
            Local line-to-continuum opacity-ratio threshold used for line
            screening/ranges; not a global spectrum-error bound.
        accwi : float
            Adaptive wavelength-grid refinement threshold evaluated on the
            largest-``mu`` ray; ignored for a fixed ``wave`` grid and not a
            global interpolation-error bound.
        keep_lineop : bool, optional
            if True do not recompute the line opacities (default: False)
        long_continuum : bool, optional
            if True the continuum is calculated at every wavelength (default: True)
        nwmax : int, optional
            maximum number of wavelength points if wavelength grid is not set with wave (default: 400000)
        wave : array, optional
            wavelength grid to use for the calculation,
            if not set will use an adaptive wavelength grid with no constant step size (default: None)

        Returns
        -------
        nw : int
            number of actual wavelength points, i.e. size of wint_seg
        wint_seg : array of shape (nwave,)
            wavelength grid, the number of wavelengthpoints is equal to the number of lines * 2 - 1
            One point in the center of each line + plus one between the next line
        sint_seg : array of shape (nmu, nwave)
            spectrum for each mu point
        cint_seg : array of shape (nmu, nwave)
            continuum for each mu point
        """
        keep_lineop = 1 if keep_lineop else 0
        long_continuum = 1 if long_continuum else 0

        # keywords = {"mu", "wave", "nwmax", "accrt", "accwi", "keep_lineop", "long_continuum"}
        nw, wave, sint, cint = _smelib.Transf(mu, wave, nwmax, accrt, accwi,
                                    keep_lineop, long_continuum)
        self._log_hlinop_warnings()

        # Resize the arrays
        wave = wave[:nw]
        sint = sint[:nw, :].T
        cint = cint[:nw, :].T

        sint = np.nan_to_num(sint, copy=False)
        cint = np.nan_to_num(cint, copy=False)

        return nw, wave, sint, cint

    def CentralDepth(self, mu, accrt):
        """
        This subroutine explicitly solves the transfer equation
        for a set of nodes on the star disk in the centers of spectral
        lines. The results are specific intensities.

        Parameters
        ----------
        mu : array of size (nmu,)
            mu values along the stellar disk to calculate
        accrt : float
            Retained for API compatibility; the current SMElib
            ``CentralDepth`` implementation does not use this value.

        Returns
        -------
        table : array of size (nlines,)
            Centeral depth (i.e. specific intensity) of each line
        """

        table = _smelib.CentralDepth(mu, accrt)
        self._log_hlinop_warnings()
        return table

    def GetLineOpacity(self, wave):
        """
        Retrieve line opacity data from the C library

        Parameters
        ----------
        wave : float
            Wavelength of the line opacity to retrieve

        Returns
        ---------
        lop : array
            line opacity
        cop : array
            continuum opacity including scatter
        scr : array
            Scatter
        tsf : array
            Total source function
        csf : array
            Continuum source function

        Notes
        -----
        The line data are prepared by ``Transf`` or ``ALMAXRange``. Before that,
        or after one of their inputs changed, ``lop`` and ``tsf`` are NaN; run
        one of the two to get them. The continuum outputs do not need this.
        """
        lop, cop, scr, tsf, csf = _smelib.GetLineOpacity(wave)
        return lop, cop, scr, tsf, csf

    def GetContinuumOpacityComponents(self, wave):
        """Return true absorption, coherent scattering, and total continuum extinction."""
        return _smelib.GetContinuumOpacityComponents(wave)

    def GetContinuumScatteringSource(self, wave):
        """Return the continuum mean intensity and source for the current geometry."""
        return _smelib.GetContinuumScatteringSource(wave)

    def GetLineRange(self):
        """ Get the effective wavelength range for each line
        i.e. the wavelengths for which the line has significant impact.
        After SetIsotopologues both endpoints equal the line center until
        Transf or ALMAXRange prepares the lines again.

        Returns
        -------
        linerange : array of size (nlines, 2)
            lower and upper wavelength for each spectral line
        """
        return _smelib.GetLineRange()

    def InputDepartureCoefficients(self, bmat, lineindex):
        """
        Input NLTE departure coefficients

        Parameters
        ----------
        bmat : array of size (2, ndepth)
            departure coefficient matrix
        lineindex : float
            index of the line in the linelist
        """
        bmat = np.atleast_2d(bmat)
        _smelib.InputDepartureCoefficients(bmat, lineindex)

    def GetDepartureCoefficients(self, line):
        """ Get the NLTE departure coefficients as stored in the C library

        Parameters
        ----------
        line : int
            requested line index, i.e. between 0 and number of lines

        Returns
        -------
        bmat : array of size (2, nrhox)
            departure coefficients for the given line index
        """
        return _smelib.GetDepartureCoefficients(line)

    def ResetDepartureCoefficients(self):
        """ Reset departure coefficients from any previous call, to ensure LTE as default """
        _smelib.ResetDepartureCoefficients()

    def GetNLTEflags(self):
        """Get an array that tells us which lines have been used with NLTE correction

        Returns
        -------
        nlte_flags : array(bool) of size (nlines,)
            True if line was used with NLTE, False if line is only LTE
        """
        nlte_flags = _smelib.GetNLTEflags()
        return nlte_flags.astype(bool)
