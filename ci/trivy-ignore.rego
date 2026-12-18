# What ci/trivy.sh leaves out of its reports
package trivy

import rego.v1

default ignore := false

# Kernel headers: hundreds of kernel vulnerabilities, but containers run the host's kernel
ignore if input.PkgName == "linux-libc-dev"
