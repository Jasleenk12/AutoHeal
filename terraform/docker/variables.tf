variable "target_external_port" {
  description = "Host port mapped to the managed target web server container"
  type        = number
  default     = 8081
}

variable "nagios_external_port" {
  description = "Host port mapped to Nagios Core web UI"
  type        = number
  default     = 8082
}
