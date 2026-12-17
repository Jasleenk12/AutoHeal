output "docker_network" {
  value = docker_network.autoheal_net.name
}

output "target_url" {
  value = "http://localhost:${var.target_external_port}"
}

output "nagios_ui_url" {
  value = "http://localhost:${var.nagios_external_port}"
}
