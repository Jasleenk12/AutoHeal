output "target_endpoint" {
  description = "Managed target HTTP endpoint"
  value       = "http://${var.target_ip}:${var.target_port}"
}

output "dashboard_endpoint" {
  description = "AutoHeal Flask dashboard URL"
  value       = "http://127.0.0.1:${var.dashboard_port}"
}

output "ansible_inventory_path" {
  description = "Generated Ansible inventory path"
  value       = local_file.ansible_inventory.filename
}

output "nagios_hosts_path" {
  description = "Generated Nagios hosts configuration path"
  value       = local_file.nagios_hosts.filename
}

output "nagios_services_path" {
  description = "Generated Nagios services configuration path"
  value       = local_file.nagios_services.filename
}
