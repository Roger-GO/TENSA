# Citing TENSA

If TENSA is part of work you publish, please cite it, and cite the engine that did the computation: ANDES, Sienna, pandapower or VeraGrid. The results of an analysis name it.

## TENSA

GitHub's **Cite this repository** button, on the repository's front page, builds a citation from [`CITATION.cff`](https://github.com/Roger-GO/TENSA/blob/main/CITATION.cff), which names the author, the repository, the license and the version. As text:

> Gracia Otalvaro, R. TENSA: an interactive web workbench for power system simulation. https://doi.org/10.5281/zenodo.24451319

As BibTeX, with `version` set to the one you ran (`tensa --version` prints it) and `year` to the year of that release:

```bibtex
@software{gracia_otalvaro_tensa,
  author  = {Gracia Otalvaro, Rogelio},
  title   = {{TENSA}: an interactive web workbench for power system simulation},
  version = {X.Y.Z},
  year    = {2027},
  doi     = {10.5281/zenodo.24451319},
  url     = {https://github.com/Roger-GO/TENSA},
  license = {GPL-3.0-or-later}
}
```

TENSA's DOI is [10.5281/zenodo.24451319](https://doi.org/10.5281/zenodo.24451319). It covers every version and resolves to the newest release. Each release also has a DOI of its own on Zenodo. The DOI of version 0.8.0 is [10.5281/zenodo.25881961](https://doi.org/10.5281/zenodo.25881961), and that of 0.7.0 is [10.5281/zenodo.24451320](https://doi.org/10.5281/zenodo.24451320).

## ANDES

The authors of [ANDES](https://github.com/CURENT/andes) ask that work that uses it cite their paper:

> Cui, H., Li, F., and Tomsovic, K. (2021). Hybrid Symbolic-Numeric Framework for Power System Modeling and Analysis. IEEE Transactions on Power Systems, 36(2), 1373-1384. [doi:10.1109/TPWRS.2020.3017019](https://doi.org/10.1109/TPWRS.2020.3017019)

```bibtex
@article{cui2021andes,
  author  = {Cui, Hantao and Li, Fangxing and Tomsovic, Kevin},
  title   = {Hybrid Symbolic-Numeric Framework for Power System Modeling and Analysis},
  journal = {IEEE Transactions on Power Systems},
  volume  = {36},
  number  = {2},
  pages   = {1373--1384},
  year    = {2021},
  doi     = {10.1109/TPWRS.2020.3017019}
}
```

## An example case

Each example case has its own references: the paper that gives its system and, for some, the dataset its file comes from. The **Cite** button of a case in the **Example cases** dialog copies them as text or as BibTeX, and `tensa examples cite <id>` prints them (`--bibtex` for BibTeX). [Example cases](examples.md) lists them for every case, with the license each one is under.

## Sienna

[Sienna](https://github.com/Sienna-Platform) is a family of Julia packages from NREL. TENSA holds a case in PowerSystems.jl, whichever of the others an analysis uses:

> Lara, J. D., Barrows, C., Thom, D., Krishnamurthy, D., and Callaway, D. (2021). PowerSystems.jl: A power system data management package for large scale modeling. SoftwareX, 15, 100747. [doi:10.1016/j.softx.2021.100747](https://doi.org/10.1016/j.softx.2021.100747)

The repository of each package says how to cite that package.

## pandapower

> Thurner, L., Scheidler, A., Schäfer, F., Menke, J.-H., Dollichon, J., Meier, F., Meinecke, S., and Braun, M. (2018). Pandapower: An Open-Source Python Tool for Convenient Modeling, Analysis, and Optimization of Electric Power Systems. IEEE Transactions on Power Systems, 33(6), 6510-6521. [doi:10.1109/TPWRS.2018.2829021](https://doi.org/10.1109/TPWRS.2018.2829021)

## VeraGrid

VeraGrid was called GridCal in earlier releases. Its [repository](https://github.com/SanPen/VeraGrid) is the place to cite. Name the version you ran; `GET /api/engines` lists the version of every engine that is installed.
