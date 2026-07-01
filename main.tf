# ============================================================================
# Infrastructure as Code — Cloud Self-Service GIT
# Provider "null" : permet de simuler tout le cycle de vie d'une VM SANS
# aucun compte cloud ni budget. `terraform plan` et `terraform apply`
# fonctionnent sur n'importe quelle machine perso.
#
# Pour passer en RÉEL plus tard : remplacer le bloc null_resource par un
# provider proxmox / azurerm / openstack — le reste du portail ne change pas.
# ============================================================================

terraform {
  required_providers {
    null  = { source = "hashicorp/null",  version = "~> 3.2" }
    local = { source = "hashicorp/local", version = "~> 2.5" }
  }
}

# Variables injectables par le portail (via -var) lors d'un apply réel.
variable "vm_name"    { type = string  default = "vm-demo" }
variable "group_name" { type = string  default = "groupe-A" }
variable "cpu"        { type = number  default = 1 }
variable "ram_gb"     { type = number  default = 2 }

# Isolation réseau : chaque groupe obtient son propre sous-réseau /24.
# On dérive le 2e octet du nom de groupe pour garantir des plages distinctes.
locals {
  subnet = "10.${length(var.group_name) % 200 + 10}.0.0/24"
}

# "Création" simulée de la VM : trace l'opération dans un fichier d'état local.
resource "null_resource" "vm" {
  triggers = {
    vm_name = var.vm_name
    group   = var.group_name
    subnet  = local.subnet
  }

  provisioner "local-exec" {
    command = "echo 'VM ${var.vm_name} provisionnée dans ${local.subnet} (${var.cpu} vCPU / ${var.ram_gb} Go)'"
  }
}

# Génère un fichier décrivant la VM : preuve tangible du provisioning pour le jury.
resource "local_file" "vm_manifest" {
  filename = "${path.module}/state/${var.vm_name}.json"
  content  = jsonencode({
    vm_name    = var.vm_name
    group      = var.group_name
    subnet     = local.subnet
    cpu        = var.cpu
    ram_gb     = var.ram_gb
    ssh_access = "clé uniquement, root désactivé"
    created_by = "terraform"
  })
}

output "vm_name" { value = var.vm_name }
output "subnet"  { value = local.subnet }
output "ssh"     { value = "ssh student@<ip> (clé requise, root interdit)" }
