
1989SHACK
=========

Welcome to the official technical documentation for **1989SHACK**.

1989SHACK is a technology-focused digital platform. This repository contains
the website and supporting application components for the
`1989SHACK website <https://1989shack.com>`_.

This documentation provides an overview of the project, its repository
structure, development considerations, and deployment configuration.

.. toctree::
   :maxdepth: 2
   :caption: Documentation

   README

Overview
--------

The ``1989shack.com`` repository is the source repository for the
1989SHACK website and its supporting application components.

The repository includes application source code, backend-related
components, and configuration files for the services used by the project.

Repository
----------

- **GitHub:** https://github.com/1989shack/1989shack.com
- **Website:** https://1989shack.com
- **Default branch:** ``main``
- **Documentation format:** reStructuredText (reST)
- **Documentation engine:** Sphinx
- **Documentation hosting:** Read the Docs

Project Components
------------------

The repository contains several project areas, including:

- ``src/`` — website and application source code.
- ``backend/`` — backend-related application components.
- ``builderhub/`` — BuilderHub project components.
- ``supabase/`` — Supabase-related project files and configuration.
- ``Dockerfile`` — container build configuration.
- ``render.yaml`` — Render service configuration.
- ``wrangler.jsonc`` — Cloudflare Workers configuration.
- ``vercel.json`` — Vercel configuration.

The presence of a configuration file does not, by itself, confirm that
a corresponding service is deployed, active, or healthy.

Development and Maintenance
---------------------------

When working with this repository:

1. Review existing project documentation before changing application code.
2. Keep credentials, API keys, private tokens, and other secrets out of Git.
3. Use environment variables or the appropriate secure secret-management
   facility for sensitive configuration.
4. Test changes before deploying them.
5. Review deployment and hosting configuration before modifying it.
6. Keep documentation consistent with the actual implementation.

Building This Documentation
----------------------------

The documentation is built with Sphinx.

To build it locally, install Sphinx:

.. code-block:: console

   python -m pip install sphinx

Then, from the repository root, run:

.. code-block:: console

   sphinx-build -b html . _build/html

Open ``_build/html/index.html`` in a browser to review the generated
documentation.

Read the Docs
-------------

Read the Docs can build and publish this documentation from the repository.

The Sphinx configuration is defined in ``conf.py`` and the Read the Docs
build configuration is defined in ``.readthedocs.yaml``.

For more information, see the
`Sphinx documentation <https://www.sphinx-doc.org/>`_ and the
`Read the Docs documentation <https://docs.readthedocs.com/>`_.

----

**1989SHACK** — Project documentation.
