variable "project_id" {
  description = "Your Google Cloud Project ID"
  type        = string
  default     = "uvu-jacob-rowe"
}

variable "region" {
  description = "GCP region for buckets, Firestore, and Cloud Functions"
  type        = string
  default     = "us-central1"
}