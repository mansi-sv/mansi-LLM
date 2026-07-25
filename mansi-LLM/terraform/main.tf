# Terraform for the mansi-LLM AKS environment.
#
# Provisions a small AKS cluster, a dedicated namespace-scoped resource group,
# and an Azure Key Vault for LLM API keys / DB connection strings - mirroring
# the AKS + Key Vault + Terraform pattern used for the Novartis ignio platform,
# applied here to an ML/LLM workload instead of a general microservice.

terraform {
  required_version = ">= 1.6.0"
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 3.100"
    }
  }

  backend "azurerm" {
    # Remote state - fill in via `terraform init -backend-config=...`
    # resource_group_name  = "tfstate-rg"
    # storage_account_name = "mansillmtfstate"
    # container_name       = "tfstate"
    # key                  = "mansi-llm.tfstate"
  }
}

provider "azurerm" {
  features {}
}

variable "location" {
  default = "centralindia"
}

variable "environment" {
  default = "dev"
}

resource "azurerm_resource_group" "this" {
  name     = "rg-mansi-llm-${var.environment}"
  location = var.location
}

resource "azurerm_kubernetes_cluster" "this" {
  name                = "aks-mansi-llm-${var.environment}"
  location            = azurerm_resource_group.this.location
  resource_group_name = azurerm_resource_group.this.name
  dns_prefix          = "mansillm${var.environment}"

  default_node_pool {
    name       = "default"
    node_count = 2
    vm_size    = "Standard_B2s"
  }

  identity {
    type = "SystemAssigned"
  }

  tags = {
    project = "mansi-llm"
    env     = var.environment
  }
}

resource "azurerm_key_vault" "this" {
  name                = "kv-mansillm-${var.environment}"
  location            = azurerm_resource_group.this.location
  resource_group_name = azurerm_resource_group.this.name
  tenant_id           = data.azurerm_client_config.current.tenant_id
  sku_name            = "standard"

  # Allow the AKS cluster's managed identity to read secrets via the
  # Key Vault CSI driver, following the same pattern as the ignio platform.
  access_policy {
    tenant_id = data.azurerm_client_config.current.tenant_id
    object_id = azurerm_kubernetes_cluster.this.identity[0].principal_id

    secret_permissions = ["Get", "List"]
  }
}

data "azurerm_client_config" "current" {}

output "kube_config" {
  value     = azurerm_kubernetes_cluster.this.kube_config_raw
  sensitive = true
}

output "key_vault_uri" {
  value = azurerm_key_vault.this.vault_uri
}
