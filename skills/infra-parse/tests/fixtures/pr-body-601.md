## How it reaches PROD

**Before**

```mermaid
flowchart LR
  dev(["Developer"]) -->|"1 · workflow_dispatch on main"| wf["app-a-build-main.yml"]
  wf -->|"2 · push"| img[("app-a-app:gh-N")]
  wf -->|"3 · create release"| rel["app-a-app-delivery-pipeline"]
  rel -->|"4 · stage 1, auto"| t1["Target target-test · test<br/>not in this repo"]
  t1 -->|"5 · a person promotes, any hour"| prod["Target target-prod · prod<br/>not in this repo"]
  push(["push → develop"]) --> wfd["app-a-build-devtest.yml"] --> pld["app-a-app-devtest-delivery-pipeline"] -->|"auto"| dt["Target target-test · devtest<br/>not in this repo"]

  classDef removed fill:#ffebe9,stroke:#cf222e,color:#82071e
  classDef changed fill:#fff8c5,stroke:#bf8700,color:#1f2328
  classDef same fill:#ffffff,stroke:#8c959f,color:#1f2328
  classDef ext stroke-dasharray:5 3
  class push,wfd,pld,t1 removed
  class wf,rel,prod changed
  class dev,img,dt same
  class t1,prod,dt ext
```

**After**

```mermaid
flowchart LR
  dev(["Developer"]) -->|"1 · merges to main"| wf["app-a-build-main.yml"]
  wf -->|"2 · push"| img[("app-a-app:gh-N<br/>app-a-app-devtest:gh-N")]
  wf --> tag["git tag app-a-app-gh-N"]
  wf -->|"3 · create release"| rel["app-a-app-delivery-pipeline"]
  rel -->|"4 · stage 1, auto"| dt["Target target-test · devtest<br/>not in this repo"]
  dt -->|"5 · a person promotes"| demo["Target target-demo · test<br/>on the cluster-test cluster"]
  demo -->|"6 · 03:00 Mon–Thu"| auto{{"Automation nightly-prod-promotion"}}
  auto --> prod["Target target-prod · prod<br/>not in this repo"]
  freeze{{"DeployPolicy app-a-app-prod-daytime-freeze"}} -.->|"blocks 06:00–23:00"| prod

  classDef added fill:#dafbe1,stroke:#2da44e,color:#116329
  classDef changed fill:#fff8c5,stroke:#bf8700,color:#1f2328
  classDef same fill:#ffffff,stroke:#8c959f,color:#1f2328
  classDef ext stroke-dasharray:5 3
  class demo,auto,freeze,tag added
  class wf,img,rel,dt,prod changed
  class dev same
  class dt,prod ext
```
