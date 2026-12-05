
import plotly.graph_objects as go


def create_architecture_figure(active_components=None):

    active_components = active_components or []

    components = [
        {
            "name": "KEYBOARD",
            "x": -5,
            "y": 0,
            "z": 0,
            "normal": "#713451",
            "active": "#E58AB2"
        },
        {
            "name": "REGISTER BANK",
            "x": 0,
            "y": 0,
            "z": 0,
            "normal": "#54243D",
            "active": "#D7A0C0"
        },
        {
            "name": "CPU",
            "x": 5,
            "y": 0,
            "z": 0,
            "normal": "#713451",
            "active": "#BD78A1"
        },
        {
            "name": "INTERRUPT",
            "x": 0,
            "y": 4,
            "z": 0,
            "normal": "#65304B",
            "active": "#F0B0C8"
        }
    ]

    fig = go.Figure()

    def add_box(x, y, z, name, color):

        dx, dy, dz = 2.0, 1.5, 1.4

        vertices = [
            [x-dx/2, y-dy/2, z-dz/2],
            [x+dx/2, y-dy/2, z-dz/2],
            [x+dx/2, y+dy/2, z-dz/2],
            [x-dx/2, y+dy/2, z-dz/2],
            [x-dx/2, y-dy/2, z+dz/2],
            [x+dx/2, y-dy/2, z+dz/2],
            [x+dx/2, y+dy/2, z+dz/2],
            [x-dx/2, y+dy/2, z+dz/2]
        ]

        faces = [
            [0, 1, 2], [0, 2, 3],
            [4, 5, 6], [4, 6, 7],
            [0, 1, 5], [0, 5, 4],
            [2, 3, 7], [2, 7, 6],
            [1, 2, 6], [1, 6, 5],
            [0, 3, 7], [0, 7, 4]
        ]

        fig.add_trace(go.Mesh3d(
            x=[v[0] for v in vertices],
            y=[v[1] for v in vertices],
            z=[v[2] for v in vertices],
            i=[f[0] for f in faces],
            j=[f[1] for f in faces],
            k=[f[2] for f in faces],
            color=color,
            opacity=1,
            flatshading=True,
            hovertext=name,
            hoverinfo="text",
            showscale=False
        ))

        fig.add_trace(go.Scatter3d(
            x=[x],
            y=[y],
            z=[z + 1.2],
            mode="text",
            text=[name],
            textfont=dict(
                size=13,
                color="#F5DFE9"
            ),
            showlegend=False,
            hoverinfo="skip"
        ))

    # Draw components with separate active colours

    for component in components:

        if component["name"] in active_components:
            color = component["active"]
        else:
            color = component["normal"]

        add_box(
            component["x"],
            component["y"],
            component["z"],
            component["name"],
            color
        )

    # Communication lines

    connections = [
        ([-4, -1], [0, 0]),
        ([1, 4], [0, 0]),
        ([0, 0], [3, 1])
    ]

    for xs, ys in connections:

        fig.add_trace(go.Scatter3d(
            x=xs,
            y=ys,
            z=[0, 0],
            mode="lines+markers",
            line=dict(
                color="#A85C7E",
                width=5
            ),
            marker=dict(
                size=4,
                color="#D7A0C0"
            ),
            showlegend=False,
            hoverinfo="skip"
        ))

    fig.update_layout(
        height=460,
        paper_bgcolor="#200012",
        plot_bgcolor="#200012",
        margin=dict(l=0, r=0, t=10, b=0),
        scene=dict(
            bgcolor="#200012",
            xaxis=dict(visible=False),
            yaxis=dict(visible=False),
            zaxis=dict(visible=False),
            aspectmode="manual",
            aspectratio=dict(
                x=2.2,
                y=1.5,
                z=1
            ),
            camera=dict(
                eye=dict(
                    x=1.6,
                    y=1.5,
                    z=1.2
                )
            )
        ),
        showlegend=False
    )

    return fig
