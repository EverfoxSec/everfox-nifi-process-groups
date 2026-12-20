# route-on-mime-type
Process Group that routes data to one of four outputs based on the MIME type of the data. This router can use custom MIME type definitions for routing decisions.

This Process Group is designed to route data to systems capable of handling "structured data" (e.g., fixed format messages of some type), "unstructured data" (typically human generated content in common office formats such as PDF). It has a separate output for archives to allow for more complex handling of archives that may contain a mixture of structured and unstructured data or need more complex inspection to determine how to route the archive.

## Parameters
This Process Group has four parameters in the Parameter Context `mime-types`:

`archive-mime-types`
: MIME types that match archives that may be need additional processing to determine how to route. This parameter is a list of MIME types with one MIME type per line. This should be limited to MIME types that can be decompressed and/or unpacked by Nifi. The plus sign (`+`) in mime types must be preceded with a backslash (`\`) to be matched.

`structured-mime-types`
: MIME types that match known types of structured data. This parameter is a list of MIME types with one MIME type per line. The plus sign (`+`) in mime types must be preceded with a backslash (`\`) to be matched.

`unstructured-mime-types`
: MIME types that match known types of unstructured data. This parameter is a list of MIME types with one MIME type per line. The plus sign (`+`) in mime types must be preceded with a backslash (`\`) to be matched.

`custom-mime-type-definitions`
: A path or URL to a [Tika](https://tika.apache.org)-compatible list of custom MIME types used to route data, or the XML of such a list. This process group will add the MIME types in this list to the default MIME types supported by Nifi. The default value, `<mime-info/>`, is an empty list, so only Nifi's default MIME types are used. This parameter must not be blank: an empty value makes the `IdentifyMimeType` processor invalid. To stop using custom MIME types, set it back to `<mime-info/>`.

## Input Ports
This Process Group has one input `Data`.

## Output Ports
This Process Group has four output ports:

`Archived Data`
: Data matching a MIME type in the `archive-mime-types` parameter.

`Structured Data`
: Data matching a MIME type in the `structured-mime-types` parameter.

`Unstructured Data`
: Data matching a MIME type in the `unstructured-mime-types` parameter.

`Unhandled`
: Any data with MIME types that is not routed to any of the other output ports.

## Custom MIME types
This process group uses a [Tika](https://tika.apache.org)-compatible list of custom MIME types used to route data.

### Matching ZIP archives with specific contents
When processing data, it is not uncommon for the data to be presented in an archive containing both the data and metadata as separate files.

This example MIME type definition for the MIME type `application/example-manifest-package+zip` expects a file that matches the ZIP [magic](https://en.wikipedia.org/wiki/File_format#Magic_number) definition (a file starting with 4 specific bytes) and contains a file named `example-manifest.xml` with the name of that file appearing within the first 100 bytes of the ZIP file.

If routing files with this definition as "structured" files, the MIME type `application/example-manifest-package+zip` would be added to the `structured-mime-types` parameter.

```xml
<?xml version="1.0" encoding="UTF-8"?>
<mime-info>
    <mime-type type="application/example-manifest-package+zip">
        <magic priority="90">
            <match value="PK\003\004" type="string" offset="0">
                <match value="example-manifest.xml" type="string" offset="0:100" />
            </match>
        </magic>
        <sub-class-of type="application/zip"/>
    </mime-type>
</mime-info>
```

Note that using such matching for ZIP archive contents means the file name being matched must be the first file added to the archive.

## Testing
The [`tests`](tests) directory contains an end-to-end test suite that imports this Process Group into a throwaway NiFi container, feeds it generated sample files, and checks which output port each file reaches.

Run locally (requires Python 3.10+ and either Podman or Docker; Podman is used when present, set `CONTAINER_ENGINE=docker` to override):

```sh
route-on-mime-type/tests/run-tests.sh 2.5.0    # the NiFi version this flow was exported from
route-on-mime-type/tests/run-tests.sh latest   # the newest NiFi 2.x release
route-on-mime-type/tests/run-tests.sh both     # default
```

Resolving `latest` queries Docker Hub with Python's default (strict) certificate checks. Behind a TLS-inspecting proxy, set `SSL_CERT_FILE` to a PEM bundle containing the proxy's CA certificates.

Extra arguments are passed to `pytest`, e.g. `run-tests.sh 2.5.0 -k unescaped-plus`. To run against an existing NiFi instead, set `NIFI_URL`, `NIFI_USERNAME`, and `NIFI_PASSWORD` and run `pytest` in `tests`. That instance must not already have a `mime-types` parameter context, and it must be able to read the input and custom MIME type files (see `tests/conftest.py`).

The [GitHub Action](../.github/workflows/route-on-mime-type.yml) runs the suite against NiFi 2.5.0 and the latest 2.x release, with both Podman and Docker, on pull requests and on pushes to `main` and `release*` branches that change this directory, and once a week.

## Support and Warranty
This software is provided "as is" under the Apache 2.0 License without warranty of any kind. This is a community contribution and is not officially supported by Everfox. For questions, please open a GitHub issue.
