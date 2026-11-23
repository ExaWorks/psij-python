import os

import subprocess

import docutils.nodes
import sphinx.domains.python
import sys

from sphinx.ext.apidoc import main

web_docs = False
if 'PSIJ_WEB_DOCS' in os.environ:
	web_docs = True

needs_sphinx = '1.6'

# Set Sphinx variables
master_doc = 'index'

project = u'PSI/J'
copyright = u'The ExaWorks Team'
if web_docs:
    html_theme = 'cloud'
else:
	html_theme = 'sphinx_rtd_theme'
html_favicon = 'favicon.ico'
autoclass_content = 'both'
add_module_names = False
python_use_unqualified_type_names = True
autodoc_mock_imports = ['flux']
nitpick_ignore = [
    ('py:class', 'distutils.version.StrictVersion'),
    ('py:class', 'distutils.version.Version'),
    ('py:class', 'packaging.version.Version')
]

if web_docs:
    templates_path = ['_templates']
    # Unfortunately sphinx-multiversion does not properly deal with 
    # setting the title to the proper version. You either get some
    # default like "0.0.1" or you get whatever the current conf.py
    # sets (i.e., the latest version).
    # See, e.g., https://github.com/Holzhaus/sphinx-multiversion/issues/61
    #
    # But we already have the version selector that displays the version,
    # so we can display that where the broken version would otherwise
    # have appeared.
    html_title = "PSI/J"


html_sidebars = {'**': ['globaltoc.html', 'relations.html', 'sourcelink.html', 'searchbox.html']}

# These are needed for the dhtml trickery
html_static_path = ["_static"]
html_js_files = ["extras.js"]
html_css_files = ["extras.css"]

# Setup Sphinx extensions (and associated variables)
extensions = [
    'sphinx.ext.autodoc',
    'sphinx.ext.napoleon',
    'sphinx.ext.intersphinx',
    'sphinx.ext.viewcode'
]


autodoc_typehints = "description"
autodoc_typehints_format = "short"
autodoc_default_options = {
    'show-inheritance': True
}
autodoc_typehints_description_target = "documented"
autodoc_preserve_defaults = True
typehints_use_signature_return = True

if web_docs:
    # properties and attributes before methods
    from sphinx.ext import autodoc
    autodoc.AttributeDocumenter.member_order = 40
    autodoc.PropertyDocumenter.member_order = 40
    autodoc.MethodDocumenter.member_order = 50


release = None
version = None
src_dir = None

def read_version(docs_dir):
    global release, version, src_dir
    src_dir = os.path.abspath(os.path.join(docs_dir, '../src'))

    sys.path.insert(0, src_dir)

    import psij
    release = psij.__version__
    version = release


my_dir = os.path.normpath(os.path.dirname(__file__))
read_version(my_dir)

intersphinx_mapping = {
    'python': (f'https://docs.python.org/3.8', None),
}

# -- Setup for Sphinx API Docs -----------------------------------------------

# Workaround since sphinx does not automatically run apidoc before a build
# Copied from https://github.com/readthedocs/readthedocs.org/issues/1139

# run api doc
def run_apidoc(sphinx):
    read_version(sphinx.srcdir)  # this sets src_dir based on the version being compiled
    output_path = os.path.join(sphinx.srcdir, '.generated')
    os.makedirs(output_path, exist_ok=True)
    generate_path = os.path.join(sphinx.srcdir, 'generate.py')
    if os.path.exists(generate_path):
        # use the generate script if it exists
        subprocess.run([sys.executable, generate_path], cwd=sphinx.srcdir, check=True, 
                       env={'PYTHONPATH': src_dir})
    else:
        main(['-f', '-t', os.path.join(my_dir, '_sphinx'), '-o', output_path, src_dir])


# This is for "More than one target found for cross-reference"
# See https://github.com/sphinx-doc/sphinx/issues/3866
from sphinx.domains.python import PythonDomain

class MyPythonDomain(PythonDomain):
    def find_obj(self, env, modname, classname, name, type, searchmode=0):
        """Ensures an object always resolves to the desired module if defined there."""
        orig_matches = PythonDomain.find_obj(self, env, modname, classname, name, type, searchmode)
        matches = []
        for match in orig_matches:
            match_name = match[0]
            desired_name = 'psij.' + name.strip('.')
            if match_name == desired_name:
                matches.append(match)
                break
        if matches:
            return matches
        else:
            return orig_matches


def _check_children(node, recurse):
    replace = {}
    found = False
    for i in range(len(node)):
        item = node[i]
        if found and isinstance(item, docutils.nodes.Text) and item.astext() == ')':
            replace[i] = ''
        if found and isinstance(item, docutils.nodes.Text) and item.astext() == ' -- ':
            replace[i] = '\n'
            para = docutils.nodes.paragraph()
            for j in range(i + 1, len(node)):
                para += node[j]
                node.remove(node[j])
            node += para

        if isinstance(item, docutils.nodes.Text) and item.astext() == ' (':
            replace[i] = ': '
            found = True
        if recurse and isinstance(item, docutils.nodes.list_item):
            _check_children(item[0], False)

    for i, t in replace.items():
        node[i] = docutils.nodes.Text(t)


def make_field(self, types, domain, items, env = None, inliner = None, location = None):
    field = self.make_field_prev(types, domain, items, env=env, inliner=inliner, location=location)
    bodynode = field[1][0]
    _check_children(bodynode, True)

    return field


# launch setup
def setup(app):
    app.add_domain(MyPythonDomain, override=True)
    if web_docs:
        sphinx.domains.python.PyTypedField.make_field_prev = sphinx.domains.python.PyTypedField.make_field
        sphinx.domains.python.PyTypedField.make_field = make_field
    app.connect('builder-inited', run_apidoc)

