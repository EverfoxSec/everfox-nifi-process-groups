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
: A path to a [Tika](https://tika.apache.org)-compatible list of custom MIME types used to route data. This process group will add this MIME types in this parameter to the default MIME types supported by Nifi.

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

## Support and Warranty
This software is provided "as is" under the Apache 2.0 License without warranty of any kind. This is a community contribution and is not officially supported by Everfox. For questions, please open a GitHub issue.
