# SPDX-FileContributor: Christophe Prud'homme <christophe.prudhomme@feelpp.org>
#
# SPDX-FileCopyrightText: 2026 University of Strasbourg
#
# SPDX-License-Identifier: GPL-3.0-only

"""Reading paths through the Toolbox examples, grouped by the question being studied."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Topic:
    """Group related inputs and studies without assuming that they are interchangeable.

    Each source lists space-separated directories relative to its case root.
    A study is an Antora page relative to the module, without the .adoc suffix.
    """

    title: str
    question: str
    solver: str = ""
    docs: str = ""
    studies: str = ""
    assets: tuple[tuple[str, str], ...] = ()


NAMES = {
    "csm": "Solid mechanics",
    "cfd": "Fluid mechanics",
    "cfpdes": "Coefficient form PDEs",
    "heat": "Heat transfer",
    "heatfluid": "Heat and fluid flow",
    "electric": "Electric conduction",
    "thermoelectric": "Thermoelectricity",
    "fsi": "Fluid–structure interaction",
    "hdg": "Hybridizable discontinuous Galerkin methods",
    "multifluid": "Multifluid flow",
    "maxwell": "Maxwell",
    "advection": "Advection",
    "alemesh": "Moving meshes",
    "levelset": "Level sets",
    "generator": "Case generators",
}


@dataclass(frozen=True)
class Preview:
    """Override the study heading or description for a particular result."""

    title: str = ""
    description: str = ""
    fragment: str = "results"
    command: str = ""


# Most studies have one result. Name the variant when a page covers several,
# and make reduced runs explicit alongside the settings from the input file.
PREVIEWS = {
    "cantilever": Preview(
        "Solid cantilever in 3D",
        "Apply a traction to the end face and locate the highest stresses near the clamp.",
        "_outputs",
    ),
    "cantilever-2d": Preview(
        "Quickstart cantilever in 2D",
        "Follow the vertical displacement along a beam under a distributed body force.",
        "results-2d",
        "run-2d",
    ),
    "solid-csm1": Preview(
        "CSM1 · Flexible beam",
        "Measure the tip deflection after four load increments with a Young’s modulus of 1.4 MPa.",
        "results-csm1",
    ),
    "solid-csm2": Preview(
        "CSM2 · Stiffer beam",
        "Increase Young’s modulus to 5.6 MPa and compare the deflection under the same load.",
        "results-csm2",
    ),
    "solid-csm3": Preview(
        "CSM3 · Transient motion",
        "Estimate the oscillation frequency from the vertical motion of the tip.",
        "results-csm3",
    ),
    "solid-sheet-rounded": Preview(
        "T9 · Rounded corner",
        "Examine how the stress spreads around the fillet of the gusset plate.",
        "results-rounded",
    ),
    "solid-sheet-sharp": Preview(
        "T9 · Sharp corner",
        "Use the same CFG with a different mesh and compare the stress at a fixed point.",
        "results-sharp",
        "command-line-sharp",
    ),
    "solid-pendulum-3d-start": Preview(
        description="Check the direction and symmetry of the first three steps through 0.03 s.",
    ),
    "solid-winch": Preview(
        description="Compare the P1 solution with exact rigid rotation through 0.003 rad.",
    ),
    "solid-suspension": Preview(
        description="Relate the P1 deflection history over 6.2 s to the period of the applied load.",
    ),
}

# The key is the full fpp selector. Each entry must resolve to a single CFG
# in the launcher release catalog and to a published result in the manual.
RUNS = {
    "solid cantilever": "Cantilever deflection and stress",
    "solid le1": "NAFEMS LE1 plate stress",
    "fluid cfd1": "Steady drag and lift",
    "fluid cfd3-start": "CFD3 start-up through 0.1 s",
    "cfpdes bratu": "Bratu solution on a square",
    "cfpdes advection-skew": "Oblique advection",
    "heat thermo2d": "Temperature history through 9.975 s",
    "electric quarter-turn": "Potential in a quarter turn",
    "thermoelectric test": "Joule heating",
    "heatfluid cavity": "Natural convection in a cavity",
}

OPTIONAL = {
    "fsi": "the FSI driver",
    "hdg": "the Poisson, coupled Poisson and elasticity drivers",
    "multifluid": "the multifluid driver",
    "maxwell": "the Maxwell driver",
}

TOPICS = {
    "csm": (
        Topic(
            "Cantilever bending",
            "Compare the mean displacement of the free end with the largest stress in the volume.",
            "cantilever",
            studies="cantilever/index",
        ),
        Topic(
            "NAFEMS stress benchmarks",
            "Check stresses at the specified points. LE1 and LE10 use different geometries and loading.",
            "NAFEMS-LE1 NAFEMS-LE10",
            studies="NAFEMS-le1/index NAFEMS-le10/index",
        ),
        Topic(
            "Turek–Hron elastic beam",
            "Follow the free tip as the beam moves under its own weight.",
            "TurekHron",
            studies="TurekHron/index",
        ),
        Topic(
            "Torsion and concentrated loads",
            "Check the end rotation of the bar at 3 rad. On the square, diagnose a missing point load.",
            "torsionbar point-force",
            studies="torsion-bar/index point-force/index",
        ),
        Topic(
            "Solenoid",
            "Locate the largest radial displacement in the coil.",
            "Solenoid",
            studies="solenoid/index",
        ),
        Topic(
            "Pendulum and rotating winch",
            "Compare the 2D history with the 3D startup. Check the winch against rigid rotation.",
            docs="pendulum2D pendulum3D rotating-winch",
            studies="pendulum2D/index pendulum3D/index rotating-winch/index",
        ),
        Topic(
            "Bracing and frames",
            "Compare deformation and stress concentrations in the ribs, T-beam and truss.",
            docs="ribs t-beam vierendeel-truss",
            studies="ribs/index t-beam/index vierendeel-truss/index",
        ),
        Topic(
            "Springs and suspension",
            "Relate the applied load to the displacement of the supports and the spring.",
            docs="spring suspension",
            studies="spring/index suspension/index",
        ),
        Topic(
            "Sensor and sheet rounding",
            "Inspect local deformation and the effect of geometry on peak stress.",
            docs="sensor sheet-rounding",
            studies="sensor/index sheet-rounding/index",
        ),
    ),
    "cfd": (
        Topic(
            "Cylinder and rigid bar",
            "Compare obstacle loads at two steady inlet speeds and follow the time-dependent wake. The shipped CFD2 and CFD3 use a second JSON for adaptation.",
            "TurekHron",
            "flow_past_cylinder",
            "TurekHron/index TurekHron/cfd1 TurekHron/cfd2 TurekHron/cfd3 flow_past_cylinder/index",
        ),
        Topic(
            "Three-dimensional cylinder wake",
            "Examine the spanwise boundaries in the three-dimensional extension of the cylinder and bar problem.",
            "TurekHronExt3d",
        ),
        Topic(
            "Oscillating cylinder",
            "Check the prescribed displacement and mesh quality criteria. The benchmark still needs a matching input set.",
            studies="oscillating_cylinder/index",
        ),
        Topic(
            "Backward-facing step",
            "Locate reattachment downstream of the step and compare velocity profiles at fixed sections.",
            "backwardfacingstep",
            "backwardstep",
            "backwardstep/index laminar_isothermal_backward_facing_step/index backwardstep/elman",
        ),
        Topic(
            "Pipe and boundary conditions",
            "Compare the inlet and outlet conditions with a fully developed Stokes profile.",
            docs="pipestokes",
            studies="pipestokes/index",
        ),
        Topic(
            "Non-Newtonian pipe flow",
            "Check the constitutive law before comparing velocity profiles with a Newtonian tube.",
            "nonnewtonian_pipe",
        ),
        Topic(
            "Oscillating plate",
            "Measure attenuation and phase lag above a wall. The study links to the external fpp inputs.",
            studies="stokes_boundary_layer/index",
        ),
        Topic(
            "Cavity and moving boundaries",
            "Identify the main recirculation zone in the cavity. Check the prescribed wall motion in the separate channel case against the exported mesh.",
            "lid-driven-cavity movingboundary",
            studies="lid-driven-cavity/index",
        ),
        Topic(
            "Turbulent channel",
            "Read the wall-normal velocity profile and check the turbulence model before comparing runs.",
            "turbulence-plane-channel",
        ),
        Topic(
            "Water in a cyclone",
            "Compare the original geometry with the inlet conditions and mesh levels in the study.",
            docs="cyclone",
            studies="cyclone/index",
        ),
        Topic(
            "Helical tube",
            "Check the flow balance and pressure drop in a coiled tube. Use the study’s local fpp catalog to reproduce the cutaway.",
            docs="spring",
            studies="spring/index",
        ),
    ),
    "cfpdes": (
        Topic(
            "Bratu equation", "Inspect the peak of the nonlinear solution on the square.", "bratu",
            studies="bratu/index",
        ),
        Topic(
            "Advection, diffusion and reaction",
            "Follow transported profiles and inspect steep layers for oscillations.",
            "adr",
            studies=(
                "advection-skew/index reaction-diffusion/index rotating-hill/index "
                "skew-supg/index drift-diffusion-1/index taylor-green-vortex/index"
            ),
        ),
        Topic(
            "Cahn–Hilliard and predator–prey models",
            "Track interface evolution for the phase field and population histories for the reaction system.",
            "cahn-hilliard predator-prey",
            studies="cahn-hilliard/index prey-predator/index",
        ),
        Topic(
            "Elliptic equations",
            "Compare the solution on a square with the singular behavior near a reentrant corner. Inspect how regularization enters the p-Laplacian.",
            "laplace square p-laplacian",
            studies="l-shaped/index p-laplacian/index two-spaces/index",
        ),
        Topic(
            "Stokes flow and cylinder wake",
            "Inspect velocity and pressure in the coefficient form of the flow equations.",
            "fluid",
            studies="stokes-cavity/index cfd2/index fluid/index",
        ),
        Topic(
            "Thermal bridges and convection",
            "Check heat flux through a thermal bridge and compare the coupling terms in the convection cases.",
            "heat heatfluid",
            studies=(
                "heat/ISO_10211_2007/index heat-plate/index natural-convection/index "
                "forced-convection/index heat/index"
            ),
        ),
        Topic(
            "Electric and magnetic fields",
            "Compare potential and temperature for the coupled problem and inspect the magnetic formulation on the square.",
            "thermoelectric magnetostatic",
            studies="magnetic/index magnet/index joule/index",
        ),
        Topic(
            "Linear elasticity and mesh motion",
            "Distinguish physical displacement from the extension of a boundary displacement into a mesh.",
            "linear-elasticity mesh-motion",
            studies="beam/index harmonic/index solid/index",
        ),
    ),
    "heat": (
        Topic(
            "Transient heat conduction",
            "Follow the recorded temperature over time and compare the last sample with the requested end time.",
            "thermo2d",
            studies="thermo2d/index",
        ),
        Topic(
            "Thermal bridges",
            "Inspect heat flow and surface temperatures for each ISO test geometry.",
            "Building",
            studies="ISO_10211_2007/index",
        ),
        Topic(
            "Buildings",
            "Compare transient heating in two rooms with steady heat loss in 3D. "
            "For the five heaters, use the geometry with separate wall and door markers.",
            docs="2Dbuilding 3Dbuilding",
            studies="2Dbuilding/index 3Dbuilding/index building-monozone/index",
        ),
        Topic(
            "Radiative cavities",
            "These benchmark specifications require radiative boundary conditions outside the standard Heat driver.",
            "cylindrical_cavity rectangular_cavity triangular_cavity",
            studies="radiative_cavity/index",
        ),
        Topic(
            "Diffusion in a cell, sphere or stent",
            "The spherical shell absorbs solute at the inner surface. "
            "The stent releases solute into a prescribed flow. Check the units and flux direction.",
            "hollow_sphere",
            "cell stent",
            "cell/index stent/index",
        ),
        Topic(
            "Cooling electronics and motors",
            "Use the external catalog for OPUS and the motor. "
            "The list below preserves the original inputs, including incomplete partitioned cases.",
            docs="opus motor",
            studies="opus/index motor/index",
        ),
        Topic(
            "Discretization checks",
            "Compare errors as the mesh or time step changes. These inputs include regression tests.",
            "h-convergence test_time-stepping testsuite",
        ),
    ),
    "heatfluid": (
        Topic(
            "Natural convection",
            "Compare velocity and temperature across the cavity and check the heated walls.",
            "NaturalConvection",
            studies="naturalconvection/index",
        ),
        Topic(
            "Forced convection",
            "Follow the wake and the temperature field downstream of a cylinder.",
            "ForcedConvection",
            "TurekHron",
            "TurekHron/index",
        ),
        Topic(
            "Indoor flows",
            "Locate recirculation and hot spots in a building or an aircraft cabin.",
            docs="2Dbuilding_NS cabin",
            studies="2Dbuilding_NS/index cabin/index",
        ),
        Topic(
            "Boundary layers and transport in a pipe",
            "Distinguish heat and mass transport. The viscous heating benchmark has no matching run here.",
            docs="boundlayer pipestockes_mass",
            studies="boundary_layer_development/index pipestokesmass/index channel_flow_with_viscous_heating/index",
        ),
    ),
    "electric": (
        Topic(
            "Quarter turn and busbar",
            "Compare potential and current density along a curved conductor and a straight busbar.",
            "quarter-turn busbar",
            studies="quarterturn/index busbar/index",
        ),
        Topic(
            "Electromagnets",
            "Identify the grounded terminal and trace the current path through each conductor.",
            "ElectroMagnets",
            studies="electromagnets/index",
        ),
        Topic(
            "Convergence on a square",
            "Compare linear and quadratic elements with a harmonic potential on three meshes.",
            studies="convergence-square/index examples",
        ),
    ),
    "thermoelectric": (
        Topic(
            "Joule heating",
            "Compare potential and temperature and identify where electrical power becomes heat.",
            "test",
            studies="joule-heating/index",
        ),
        Topic(
            "Electromagnets",
            "Check the material laws before comparing constant and temperature-dependent conductivity.",
            "ElectroMagnets/HL-31_H1 ElectroMagnets/bitter",
            "electromagnet",
            "electromagnet/index",
        ),
        Topic(
            "Quarter turn",
            "Compare the computed temperature against a radial profile and inspect the surface cooling law.",
            "ElectroMagnets/quarterturn",
            studies="quarterturn/index",
            assets=(
                (
                    "toolboxes/thermoelectric/cases/ElectroMagnets/quarterturn/quarterturn.py",
                    "Radial solution in Python",
                ),
                (
                    "toolboxes/modules/thermoelectric/examples/quarterturn2d/quarterturn2d.py",
                    "Symbolic coefficients in Python",
                ),
            ),
        ),
        Topic(
            "Convergence and thermoelectric cooling",
            "The convergence inputs test field errors. The Peltier model is a separate specification.",
            "cvg",
            studies="peltier/index",
        ),
    ),
    "fsi": (
        Topic(
            "Elastic cavity",
            "Track the moving interface and compare the coupling settings with the manual.",
            "cavity2d",
            studies="lid-driven-cavity/index",
        ),
        Topic(
            "Turek–Hron benchmark",
            "Relate beam-tip motion to fluid forces over the same sampling interval.",
            "TurekHron",
            studies="TurekHron/index",
        ),
        Topic(
            "Pressure waves",
            "Compare pressure histories and wall displacement along the tube.",
            "wavepressure2d wavepressure3d",
            studies="wavepressure2d/index wavepressure3d/index",
        ),
        Topic(
            "Inflation",
            "Inspect the matching fluid and solid boundaries as the volume expands.",
            docs="balloon",
            studies="box/index structure/index",
        ),
        Topic(
            "Moving boundaries and magneto cases",
            "Check the interface motion and the mesh update strategy before comparing solver settings.",
            "magneto movingboundary",
        ),
    ),
    "hdg": (
        Topic(
            "Poisson and transport",
            "Compare potential and flux. Check the boundary conditions before comparing quarter-turn variants.",
            "poisson/convection-diffusion poisson/cylinder poisson/mixed-poisson poisson/nonlinear poisson/parabolic poisson/quarter-turn poisson/testHDG",
        ),
        Topic(
            "Circuit coupling",
            "Compare the response at the circuit terminal. Check the FMI dependencies in the manual.",
            "coupledpoisson",
        ),
        Topic(
            "Elasticity",
            "Inspect stress and displacement on the two quarter-turn meshes.",
            "elasticity",
        ),
        Topic(
            "Thermoelectric coupling",
            "Compare the electric and thermal fields of the conductor.",
            "thermoelectric",
        ),
        Topic(
            "Darcy flow and transistor models",
            "Compare pressure and flux on the channel and square. The RED geometry represents a floating-gate transistor.",
            "poisson/red",
            "2Dchannel usquare red",
            "2Dchannel/index usquare/index red/index",
        ),
        Topic(
            "Legacy HDG inputs",
            "The solver marks the attic as unmaintained. Use these files only to trace earlier formulations and test settings.",
            "attic",
        ),
    ),
    "multifluid": (
        Topic(
            "Drops",
            "Compare interface shape and rise speed, and distinguish the ellipsoidal and skirted regimes.",
            "drop",
            studies="drop2d/index drop3d/index",
        ),
        Topic(
            "Shear and channel flow",
            "Track the interface under shear, at rest and in a Poiseuille profile.",
            "square sheared_sphere",
        ),
        Topic(
            "Vesicles",
            "Compare resting shapes and follow orientation over time for tank-treading and tumbling.",
            "vesicle_rest vesicle_shear",
        ),
    ),
    "maxwell": (
        Topic(
            "Magnetostatic tests",
            "Check which magnetic potential and basis the driver uses before interpreting errors under refinement.",
            "test cvg",
        ),
        Topic(
            "Magnetic benchmarks",
            "Compare field values along the specified lines and the harmonic content of the magnet.",
            studies="Tws/index Torus/index Inductor/index Harmonic/index",
        ),
        Topic(
            "Quasi-static models",
            "Identify where the electric scalar potential couples to the magnetic vector potential.",
            studies="mqs/index mqs/AV",
        ),
    ),
    "advection": (
        Topic(
            "Transport on a ring and a square",
            "Follow a transported profile and check how the boundary conditions affect the solution.",
            "ring square",
        ),
    ),
    "alemesh": (
        Topic(
            "Mesh motion",
            "Inspect mesh displacement and element quality as the boundary moves.",
            "TurekHron horsesaddle sphere",
        ),
        Topic(
            "Mesh adaptation",
            "Compare element sizes before and after adaptation. Check the mesh rules separately from the solver time step.",
            "meshadaptation",
        ),
    ),
    "levelset": (
        Topic(
            "Interface transport",
            "Locate the zero contour and follow its position on each domain.",
            "injector square tube",
        ),
    ),
    "generator": (
        Topic(
            "Parameterized heat problem",
            "Choose the dimension and parameters using the generator. Inspect the resulting geometry and model before running a case.",
            "heat_nirb",
            assets=(
                ("toolboxes/generator/cases/heat_nirb/cube_generator.py", "Cube generator"),
                (
                    "toolboxes/generator/cases/heat_nirb/case_generator_cube.adoc",
                    "Generator options",
                ),
            ),
        ),
        Topic(
            "Thermal fin",
            "Generate a consistent set of parameters, geometry and material properties from the templates.",
            "thermal_fin",
            assets=(
                (
                    "toolboxes/generator/cases/thermal_fin/case_generator_thermal_fin.py",
                    "Thermal fin generator",
                ),
                (
                    "toolboxes/generator/cases/thermal_fin/case_generator_thermal_fin.adoc",
                    "Generator options",
                ),
            ),
        ),
    ),
}

# Related workflows have their own drivers or Python harness. They do not
# enter the counts of configurations under the two Toolbox roots.
RELATED = {
    "cfpdes": (
        ("python/notebooks/notebook-toolbox-cfpdes.ipynb", "Laplacian notebook"),
        ("toolboxes/python/tests/test_cfpdes_remesh.py", "Python remeshing test"),
        ("mor/apps/opusheat/opusheat-cfpdes.cfg", "Reduced model for electronics cooling"),
    ),
    "cfd": (
        ("toolboxes/python/tests/test_fluid.py", "Python flow tests"),
        ("mor/examples/eads/eadsmfem.cfg", "Air flow in an electronics cooling model"),
    ),
    "csm": (
        ("toolboxes/python/tests/test_solid_nafems_le1.py", "Python test of the LE1 plate"),
        (
            "feelpp/quickstart/elasticity/cases/solenoid/solenoid.cfg",
            "Elasticity quickstart on a solenoid",
        ),
    ),
    "electric": (("toolboxes/python/tests/test_electric.py", "Python conduction tests"),),
    "heat": (
        ("python/notebooks/notebook-toolbox-heat.ipynb", "Heat transfer notebook"),
        ("toolboxes/python/tests/test_heat_time_stepping.py", "Python time integration test"),
        ("mor/apps/opusheat/opusheat-heat.cfg", "Reduced heat model for electronics cooling"),
        ("mor/cases/nirb/square/square.cfg", "Non-intrusive reduced basis on a square"),
        ("mor/cases/thermal-fin/2d/thermal-fin.cfg", "Two-dimensional thermal fin"),
        ("mor/cases/thermal-fin/3d/thermal-fin.cfg", "Three-dimensional thermal fin"),
        (
            "mor/examples/eye2brain/compFE-RB.py",
            "Finite element and reduced basis comparison for the eye",
        ),
    ),
    "heatfluid": (("toolboxes/python/tests/test_heatfluid.py", "Python coupled flow tests"),),
    "thermoelectric": (
        ("toolboxes/python/tests/test_thermoelectric.py", "Python thermoelectric tests"),
        (
            "mor/examples/thermoelectric/bs-alpha-hel/HL-31_H1.cfg",
            "Electromagnet with a Biot–Savart model",
        ),
    ),
    "hdg": (("toolboxes/python/tests/test_hdg.py", "Python HDG tests"),),
}
