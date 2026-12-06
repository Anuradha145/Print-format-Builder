# AI Print Studio

Create safe, editable Jinja print formats from an existing PDF or image. The app stores generated output in a custom Frappe Print Format; it never replaces an existing format.

## Developer setup

Install this app in a Frappe bench with `bench get-app /path/to/Print-format-Builder` and `bench --site <site> install-app print_studio`. Run `bench build --app print_studio` and `bench --site <site> migrate`.

The package supports Frappe 14 through 16 for local compatibility; Marketplace release branches target the supported Frappe release line.
