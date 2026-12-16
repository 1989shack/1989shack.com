
1989SHACK
=========

Website and Application Repository
----------------------------------

This repository contains the source code and supporting configuration
for the 1989SHACK website.

Website: https://1989shack.com

Repository: https://github.com/1989shack/1989shack.com

Branch: ``main``

About the Project
----------------

1989SHACK is a technology-focused digital platform. This repository
contains website source code, supporting application components,
backend-related files, and deployment configuration.

The purpose of this repository is to maintain the website and its
associated software components in a version-controlled environment.

Repository Structure
--------------------

The repository includes the following main areas:

.. code-block:: text

   1989shack.com/
   |
   +-- src/              Website and application source
   +-- backend/          Backend-related components
   +-- builderhub/       BuilderHub components
   +-- supabase/         Supabase-related files
   |
   +-- Dockerfile        Container build configuration
   +-- render.yaml       Render configuration
   +-- wrangler.jsonc    Cloudflare Workers configuration
   +-- vercel.json       Vercel configuration
   |
   +-- index.rst         Sphinx documentation homepage
   +-- README.rst        Repository overview
   +-- conf.py           Sphinx configuration
   +-- .readthedocs.yaml Read the Docs build configuration

The structure above is an overview, not a complete inventory. Individual
directories may contain additional files and documentation.

Getting Started
---------------

1. Open the repository:

   https://github.com/1989shack/1989shack.com

2. Review the existing project files and documentation.

3. Clone the repository if you have permission:

   .. code-block:: console

      git clone https://github.com/1989shack/1989shack.com.git

4. Enter the project directory:

   .. code-block:: console

      cd 1989shack.com

5. Review the project-specific setup instructions before installing
   dependencies or starting services.

Development Guidelines
----------------------

When contributing to this repository:

- Keep changes focused and documented.
- Follow the existing project structure and coding conventions.
- Test changes before deployment.
- Avoid committing generated files unless the project requires them.
- Do not commit passwords, API keys, private keys, access tokens,
  database credentials, or other secrets.
- Use secure environment variables or secret-management facilities.
- Review configuration changes before merging them into ``main``.

Deployment Configuration
------------------------

The repository contains configuration files associated with deployment
and hosting platforms.

These include:

- ``Dockerfile``
- ``render.yaml``
- ``wrangler.jsonc``
- ``vercel.json``

These files describe configuration used by the project. Their presence
does not independently verify that a deployment is currently active,
successful, or connected to production.

Do not change DNS records, production environment variables, database
settings, or hosting services without reviewing the intended impact
and obtaining the appropriate authorization.

Documentation
-------------

Project documentation uses reStructuredText (reST) and Sphinx.

The main documentation files are:

- ``index.rst`` — documentation homepage and navigation.
- ``README.rst`` — repository overview and development guide.
- ``conf.py`` — Sphinx configuration.
- ``.readthedocs.yaml`` — Read the Docs build configuration.

Build the documentation locally:

.. code-block:: console

   python -m pip install sphinx
   sphinx-build -b html . _build/html

The generated HTML documentation is available in:

.. code-block:: text

   _build/html/

Read the Docs can build the documentation from the configured repository
and publish the resulting website.

Security
--------

Security is important to the maintenance of this repository.

- Never publish credentials or private tokens.
- Do not place secrets in source files or documentation.
- Review dependencies and configuration before deployment.
- Protect production systems from unreviewed changes.
- Verify backups and recovery procedures where applicable.

License
-------

Refer to the repository's license file, if present, for the applicable
terms governing the use and distribution of this project.

Project Information
-------------------

:Project: 1989SHACK
:Website: https://1989shack.com
:Repository: https://github.com/1989shack/1989shack.com
:Primary branch: main
:Documentation: Sphinx and Read the Docs

----

**1989SHACK** — Technology, development, and digital services.
