from setuptools import find_packages, setup

setup(
    name="print_studio",
    version="1.0.0",
    packages=find_packages(include=["print_studio*"]),
    include_package_data=True,
    install_requires=["pdfplumber>=0.10,<1"],
)
