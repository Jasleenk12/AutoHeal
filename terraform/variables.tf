variable "project_name" {
  description = "Project identifier"
  type        = string
  default     = "AutoHeal"
}

variable "environment" {
  description = "Deployment environment (local-lab or virtualbox-cluster)"
  type        = string
  default     = "local-lab"
}

variable "target_host_name" {
  description = "Logical host name monitored by Nagios"
  type        = string
  default     = "local-target"
}

variable "target_ip" {
  description = "Target IP address for local active checks"
  type        = string
  default     = "127.0.0.1"
}

variable "target_port" {
  description = "HTTP port of the managed target web service"
  type        = number
  default     = 8081
}

variable "vm_target_ip" {
  description = "Private network IP of the VirtualBox Ubuntu target VM"
  type        = string
  default     = "192.168.56.11"
}

variable "ansible_user" {
  description = "SSH user for Ansible automation on remote target VMs"
  type        = string
  default     = "autoheal"
}

variable "nagios_max_check_attempts" {
  description = "Retries before Nagios transitions from SOFT to HARD state"
  type        = number
  default     = 3
}

variable "nagios_check_interval" {
  description = "Seconds between active Nagios service checks in lab mode"
  type        = number
  default     = 8
}

variable "dashboard_port" {
  description = "Port where the AutoHeal Flask dashboard listens"
  type        = number
  default     = 5050
}
