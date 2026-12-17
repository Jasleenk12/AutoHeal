locals {
  project_root = abspath("${path.module}/..")
  ansible_dir  = "${local.project_root}/ansible"
  nagios_dir   = "${local.project_root}/nagios"
  target_dir   = "${local.project_root}/target_web"
  config_dir   = "${local.project_root}/config"
}

# 1. Provision Ansible inventory consumed by recovery & drift playbooks
resource "local_file" "ansible_inventory" {
  filename = "${local.ansible_dir}/inventory.ini"
  content  = <<-EOT
    # Managed by Terraform (terraform/main.tf) - DO NOT EDIT MANUALLY
    [local_targets]
    ${var.target_host_name} ansible_host=${var.target_ip} ansible_connection=local target_port=${var.target_port} project_root=${local.project_root}

    [webservers]
    target-vm ansible_host=${var.vm_target_ip} ansible_user=${var.ansible_user} ansible_ssh_common_args='-o StrictHostKeyChecking=no'
  EOT
}

# 2. Provision Nagios Core host definitions
resource "local_file" "nagios_hosts" {
  filename = "${local.nagios_dir}/hosts.cfg"
  content  = <<-EOT
    # Managed by Terraform (terraform/main.tf)
    define host {
        use                     linux-server
        host_name               ${var.target_host_name}
        alias                   AutoHeal Managed Target (${var.environment})
        address                 ${var.target_ip}
        max_check_attempts      3
        check_period            24x7
        notification_interval   30
        notification_period     24x7
    }

    define host {
        use                     linux-server
        host_name               target-vm
        alias                   Ubuntu Target Web Server VM
        address                 ${var.vm_target_ip}
        max_check_attempts      3
        check_period            24x7
        notification_interval   30
        notification_period     24x7
    }
  EOT
}

# 3. Provision Nagios Core service & event-handler definitions
resource "local_file" "nagios_services" {
  filename = "${local.nagios_dir}/services.cfg"
  content  = <<-EOT
    # Managed by Terraform (terraform/main.tf)
    define service {
        use                     generic-service
        host_name               ${var.target_host_name}
        service_description     HTTP
        check_command           check_local_http!${var.target_port}
        max_check_attempts      ${var.nagios_max_check_attempts}
        check_interval          ${var.nagios_check_interval}
        retry_interval          4
        event_handler           autoheal_handler
        event_handler_enabled   1
    }

    define service {
        use                     generic-service
        host_name               ${var.target_host_name}
        service_description     CPU_LOAD
        check_command           check_local_load!4.0,3.0,2.5!8.0,6.0,5.0
        max_check_attempts      ${var.nagios_max_check_attempts}
        check_interval          ${var.nagios_check_interval}
    }

    define service {
        use                     generic-service
        host_name               ${var.target_host_name}
        service_description     MEMORY_USAGE
        check_command           check_local_mem!80!90
        max_check_attempts      ${var.nagios_max_check_attempts}
        check_interval          ${var.nagios_check_interval}
    }

    define service {
        use                     generic-service
        host_name               ${var.target_host_name}
        service_description     DISK_USAGE
        check_command           check_local_disk!80!90
        max_check_attempts      ${var.nagios_max_check_attempts}
        check_interval          ${var.nagios_check_interval}
    }

    # Remote Ubuntu VM services (VirtualBox / Cloud target)
    define service {
        use                     generic-service
        host_name               target-vm
        service_description     HTTP
        check_command           check_http
        max_check_attempts      ${var.nagios_max_check_attempts}
        event_handler           autoheal_handler
        event_handler_enabled   1
    }

    define service {
        use                     generic-service
        host_name               target-vm
        service_description     SSH
        check_command           check_ssh
        max_check_attempts      ${var.nagios_max_check_attempts}
    }
  EOT
}

# 4. Provision desired golden web page content (source of truth for drift detection)
resource "local_file" "desired_web_content" {
  filename = "${local.target_dir}/desired_index.html"
  content  = <<-EOT
    <!doctype html>
    <html lang="en">
    <head>
      <meta charset="utf-8">
      <title>AutoHeal Target Web Service</title>
      <style>
        body { font-family: system-ui, sans-serif; background: #0f172a; color: #e2e8f0; display: grid; place-items: center; min-height: 100vh; margin: 0; }
        .card { background: #1e293b; border: 1px solid #334155; border-radius: 12px; padding: 2rem 2.5rem; max-width: 540px; box-shadow: 0 10px 30px rgba(0,0,0,0.4); }
        .badge { display: inline-block; background: #10b981; color: #052e16; font-weight: 700; padding: 0.25rem 0.7rem; border-radius: 999px; font-size: 0.8rem; }
        code { background: #0f172a; padding: 0.15rem 0.4rem; border-radius: 4px; color: #38bdf8; }
      </style>
    </head>
    <body>
      <div class="card">
        <span class="badge">HEALTHY • MANAGED BY TERRAFORM &amp; ANSIBLE</span>
        <h1>AutoHeal Target Server</h1>
        <p>Host: <code>${var.target_host_name}</code> | Endpoint: <code>http://${var.target_ip}:${var.target_port}</code></p>
        <p>Monitored continuously by <strong>Nagios</strong> and self-healed via <strong>Ansible</strong> playbooks.</p>
      </div>
    </body>
    </html>
  EOT
}

# 5. Export unified infrastructure manifest for the monitoring engine & Flask dashboard
resource "local_file" "terraform_manifest" {
  filename = "${local.config_dir}/terraform_manifest.json"
  content = jsonencode({
    project_name              = var.project_name
    environment               = var.environment
    provisioned_by            = "Terraform"
    target_host_name          = var.target_host_name
    target_ip                 = var.target_ip
    target_port               = var.target_port
    vm_target_ip              = var.vm_target_ip
    nagios_max_check_attempts = var.nagios_max_check_attempts
    nagios_check_interval     = var.nagios_check_interval
    dashboard_port            = var.dashboard_port
    managed_files = [
      "ansible/inventory.ini",
      "nagios/hosts.cfg",
      "nagios/services.cfg",
      "target_web/desired_index.html"
    ]
  })
}

# 6. Run Ansible bootstrap playbook whenever infrastructure configuration changes
resource "null_resource" "ansible_bootstrap" {
  triggers = {
    inventory_sha = local_file.ansible_inventory.content_sha256
    web_html_sha  = local_file.desired_web_content.content_sha256
    manifest_sha  = local_file.terraform_manifest.content_sha256
  }

  provisioner "local-exec" {
    working_dir = local.project_root
    command     = "ansible-playbook -i ansible/inventory.ini ansible/playbooks/bootstrap_web.yml"
  }

  depends_on = [
    local_file.ansible_inventory,
    local_file.desired_web_content,
    local_file.terraform_manifest
  ]
}
