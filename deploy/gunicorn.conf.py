"""Avoid storing webhook verification tokens or search values in access logs."""
accesslog = "-"
access_log_format = '%(h)s %(m)s %(U)s %(s)s %(L)s'
