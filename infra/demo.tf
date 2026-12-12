# Public demo: CloudFront (HTTPS) → Application Load Balancer → Streamlit UI.
# Everything here exists only when var.public_demo is true, so the load balancer
# costs nothing when you're not demoing. The API itself is never public: the UI
# reaches it over localhost inside the same ECS task.

# An ALB needs subnets in two availability zones
data "aws_availability_zones" "available" {
  state = "available"
}

resource "aws_subnet" "public_b" {
  vpc_id                  = aws_vpc.main.id
  cidr_block              = "10.0.2.0/24"
  availability_zone       = data.aws_availability_zones.available.names[1]
  map_public_ip_on_launch = true

  tags = { Name = "financial-agent-public-subnet-b" }
}

resource "aws_route_table_association" "rta_b" {
  subnet_id      = aws_subnet.public_b.id
  route_table_id = aws_route_table.public.id
}

# Only CloudFront can reach the load balancer, so nobody can skip HTTPS or the CDN
data "aws_ec2_managed_prefix_list" "cloudfront" {
  name = "com.amazonaws.global.cloudfront.origin-facing"
}

resource "aws_security_group" "alb_sg" {
  count       = var.public_demo ? 1 : 0
  name        = "financial-agent-alb-sg"
  description = "HTTP from CloudFront only"
  vpc_id      = aws_vpc.main.id

  ingress {
    description     = "HTTP from CloudFront"
    from_port       = 80
    to_port         = 80
    protocol        = "tcp"
    prefix_list_ids = [data.aws_ec2_managed_prefix_list.cloudfront.id]
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

# The UI container accepts traffic from the load balancer only
resource "aws_security_group_rule" "ui_from_alb" {
  count                    = var.public_demo ? 1 : 0
  type                     = "ingress"
  description              = "Streamlit UI from the load balancer"
  from_port                = 8501
  to_port                  = 8501
  protocol                 = "tcp"
  security_group_id        = aws_security_group.ecs_sg.id
  source_security_group_id = aws_security_group.alb_sg[0].id
}

resource "aws_lb" "demo" {
  count              = var.public_demo ? 1 : 0
  name               = "financial-agent-demo"
  load_balancer_type = "application"
  security_groups    = [aws_security_group.alb_sg[0].id]
  subnets            = [aws_subnet.public.id, aws_subnet.public_b.id]
  idle_timeout       = 300 # Streamlit keeps a websocket open; answers can take a while
}

resource "aws_lb_target_group" "ui" {
  count       = var.public_demo ? 1 : 0
  name        = "financial-agent-ui"
  port        = 8501
  protocol    = "HTTP"
  target_type = "ip"
  vpc_id      = aws_vpc.main.id

  health_check {
    path                = "/_stcore/health"
    matcher             = "200"
    interval            = 30
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }

  # Streamlit sessions live in one container's memory: keep each visitor on it
  stickiness {
    type            = "lb_cookie"
    cookie_duration = 86400
    enabled         = true
  }
}

resource "aws_lb_listener" "http" {
  count             = var.public_demo ? 1 : 0
  load_balancer_arn = aws_lb.demo[0].arn
  port              = 80
  protocol          = "HTTP"

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.ui[0].arn
  }
}

# CloudFront gives a free HTTPS address (*.cloudfront.net): no domain needed
resource "aws_cloudfront_distribution" "demo" {
  count       = var.public_demo ? 1 : 0
  enabled     = true
  comment     = "TrueNorth public demo"
  price_class = "PriceClass_100"

  origin {
    domain_name = aws_lb.demo[0].dns_name
    origin_id   = "alb"

    custom_origin_config {
      http_port              = 80
      https_port             = 443
      origin_protocol_policy = "http-only"
      origin_ssl_protocols   = ["TLSv1.2"]
      origin_read_timeout    = 60
    }
  }

  default_cache_behavior {
    target_origin_id       = "alb"
    viewer_protocol_policy = "redirect-to-https"
    allowed_methods        = ["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"]
    cached_methods         = ["GET", "HEAD"]
    compress               = true

    # AWS managed policies: CachingDisabled, AllViewer (forwards the stickiness cookie
    # and the headers Streamlit's websocket needs)
    cache_policy_id          = "4135ea2d-6df8-44a3-9df3-4b5a84be39ad"
    origin_request_policy_id = "216adef6-5c7f-47e4-b989-5492eafa07d3"
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  viewer_certificate {
    cloudfront_default_certificate = true
  }
}

# Spend guard: email when the month's AWS bill is forecast to pass 80% of the budget
resource "aws_budgets_budget" "monthly" {
  count        = var.alert_email == "" ? 0 : 1
  name         = "financial-agent-monthly"
  budget_type  = "COST"
  limit_amount = var.monthly_budget_usd
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 80
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = [var.alert_email]
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.alert_email]
  }
}
