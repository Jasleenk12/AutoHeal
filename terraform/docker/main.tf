terraform {
  required_version = ">= 1.5.0"
  required_providers {
    docker = {
      source  = "kreuzwerker/docker"
      version = "~> 3.0"
    }
  }
}

provider "docker" {}

resource "docker_network" "autoheal_net" {
  name = "autoheal-network"
}

resource "docker_image" "target_nginx" {
  name = "nginx:alpine"
}

resource "docker_container" "autoheal_target" {
  name  = "autoheal-target"
  image = docker_image.target_nginx.image_id

  networks_advanced {
    name = docker_network.autoheal_net.name
  }

  ports {
    internal = 80
    external = var.target_external_port
  }

  restart = "unless-stopped"
}

resource "docker_image" "autoheal_nagios" {
  name = "jasonrivers/nagios:latest"
}

resource "docker_container" "autoheal_nagios" {
  name  = "autoheal-nagios"
  image = docker_image.autoheal_nagios.image_id

  networks_advanced {
    name = docker_network.autoheal_net.name
  }

  ports {
    internal = 80
    external = var.nagios_external_port
  }

  restart = "unless-stopped"

  depends_on = [docker_container.autoheal_target]
}
