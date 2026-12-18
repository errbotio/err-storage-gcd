err-storage-gcd
===============

*This is a storage plugin for [Errbot](https://errbot.io/) that uses
[Google Cloud Datastore](https://cloud.google.com/datastore/docs/concepts/overview)
for persistent storage.*


Installation
------------

### Using `pip` (entry point package)

```bash
pip install git+https://github.com/errbotio/err-storage-gcd.git
```

Errbot will automatically discover the storage plugin via the `errbot.backend_plugins` entry point.

### Using a local clone (`BOT_EXTRA_STORAGE_PLUGINS_DIR`)

1. Clone this repository into a directory of your choice:

   ```bash
   mkdir -p /path/to/err-storage
   cd /path/to/err-storage
   git clone https://github.com/errbotio/err-storage-gcd.git
   ```

2. Install the Python dependencies:

   ```bash
   pip install -r /path/to/err-storage/err-storage-gcd/requirements.txt
   ```

3. Point `BOT_EXTRA_STORAGE_PLUGINS_DIR` in your Errbot `config.py` at the cloned directory:

   ```python
   BOT_EXTRA_STORAGE_PLUGINS_DIR = "/path/to/err-storage/err-storage-gcd"
   ```


Configuration & Usage
---------------------

1. Create a service account with access to Google Cloud Datastore in the Google Cloud Console and download its JSON key file.
2. Save the key file in Errbot's data directory as `servacc.json`, or save it elsewhere and set `accountfile` in `STORAGE_CONFIG`.
3. Configure Errbot's `config.py`:

   ```python
   STORAGE = "GoogleCloudDatastore"
   STORAGE_CONFIG = {
       "project": "foo-bar-123",  # Your Google Cloud project ID
       "accountfile": "/path/to/service-account.json",  # Optional; defaults to <BOT_DATA_DIR>/servacc.json
       "namespace": "Errbot",  # Optional; defaults to "Errbot"
   }
   ```

   To use [Application Default Credentials](https://cloud.google.com/docs/authentication/application-default-credentials)
   (for example via `GOOGLE_APPLICATION_CREDENTIALS` or Workload Identity) instead of an explicit key file, set
   `"accountfile": None`.

4. Start Errbot in text mode to verify your setup:

   ```bash
   errbot -T
   ```

If you want to migrate from local storage to Google Cloud Datastore, back up your bot data with `STORAGE` commented out,
then restore it with `STORAGE = "GoogleCloudDatastore"` enabled.

### Data Format

The plugin creates one Datastore entity kind per Errbot plugin inside the configured Datastore namespace
(`Errbot` by default). Each entity stores a single unindexed `value` property containing the `jsonpickle`-encoded
Python object.


Testing & Development
---------------------

Requires Python 3.12 or newer.

1. Create a virtual environment and install the plugin with development dependencies:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install ".[dev]"
   ```

2. Run the test suite:

   ```bash
   pytest -v
   ```

3. Run linting, import sorting, and formatting checks (or install the git pre-commit hook):

   ```bash
   ruff check .
   ruff format --check .
   ```

   To run checks automatically before every commit:

   ```bash
   pre-commit install
   pre-commit run --all-files
   ```
