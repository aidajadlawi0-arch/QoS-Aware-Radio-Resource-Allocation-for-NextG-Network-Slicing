📡 Dynamic Radio Resource Allocation Using xApp in O-RAN

📌 Project Overview

This project focuses on the dynamic allocation of radio resources in 5G and Next-Generation (NextG) networks using an intelligent xApp deployed in an O-RAN (Open Radio Access Network) environment.

The objective is to improve resource utilization and Quality of Service (QoS) by dynamically adjusting radio resource allocation according to network conditions and traffic requirements.

The solution is implemented and evaluated using a real O-RAN testbed based on FlexRIC and Near-Real-Time RIC.

🎯 Project Objectives

Develop an xApp for dynamic radio resource allocation.

Monitor radio network conditions using E2 interfaces.

Implement QoS-aware resource allocation policies.

Dynamically adjust resource distribution between User Equipments (UEs).

Evaluate network performance using Key Performance Indicators (KPIs).

Improve resource utilization while maintaining QoS requirements.

🏗️ System Architecture

The proposed solution follows the O-RAN architecture.

Main components:

Near-RT RIC: Near-Real-Time RAN Intelligent Controller.

xApp: Implements resource allocation and decision-making logic.

FlexRIC: Provides the RIC platform and E2 Service Model support.

E2 Node: Provides access to radio network information.

UEs: User Equipments generating network traffic.

KPM Service Model: Collects and monitors network performance indicators.

MAC Service Model: Provides radio resource and scheduling-related information.

Architecture Workflow

The xApp connects to the Near-RT RIC.

Network measurements are collected through E2 Service Models.

The xApp analyzes radio conditions and QoS indicators.

A resource allocation decision is generated.

Radio resource allocation is updated according to the implemented policy.

Network KPIs are monitored to evaluate the impact of the decision.

🛠️ Technologies and Tools

Technology

Role

O-RAN

Open RAN architecture

FlexRIC

Near-RT RIC platform

Python

xApp development

E2 Interface

Communication with E2 nodes

MAC Service Model

Radio resource monitoring

KPM Service Model

KPI monitoring

Linux

Testbed environment

iperf3

Network traffic generation and measurement

⚙️ Resource Allocation Strategy

The xApp implements a dynamic resource allocation mechanism based on radio conditions and QoS requirements.

The proposed approach includes:

Monitoring radio resource utilization.

Evaluating traffic and QoS conditions.

Detecting overloaded and underutilized slices.

Adjusting resource allocation dynamically.

Applying decision thresholds and cooldown mechanisms to avoid unnecessary reallocations.

QoS-Aware Decision Mechanism

The allocation strategy considers QoS indicators such as:

Throughput

Packet loss

Resource utilization

Traffic demand

The objective is to allocate radio resources according to service requirements while maintaining efficient utilization of available resources.

🧪 Experimental Environment

The project is evaluated on a real O-RAN testbed using FlexRIC.

Testbed Configuration

Parameter

Configuration

RIC Platform

FlexRIC

Controller

Near-RT RIC

xApp Language

Python

MAC Service Model

Enabled

KPM Service Model

Enabled

Number of E2 Nodes

1

Number of UEs

2

Traffic Generator

iperf3

Resource Allocation

Dynamic

Experimental Scenarios

Different network traffic conditions are considered to evaluate the behavior of the proposed allocation mechanism.

The experiments focus on:

Initial radio resource distribution.

Traffic variation between UEs.

QoS-aware resource reallocation.

Performance monitoring before and after reallocation.

📊 Performance Evaluation

The performance of the proposed xApp is evaluated using network KPIs.

Main evaluation metrics:

Throughput (Mbit/s)

Packet loss (%)

Jitter (ms)

Radio resource utilization

QoS satisfaction

These metrics help assess the effectiveness of dynamic resource allocation under different traffic conditions.

🚀 Installa
